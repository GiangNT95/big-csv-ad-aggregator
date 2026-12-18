# Research: Ad Performance Aggregator

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Date**: 2026-12-17

All measurements: Intel Core Ultra 9 185H (16 cores / 22 threads), 31.5 GB RAM, Windows 11, Python 3.12.16, Polars 2.2.0, psutil 7.2.2, 8 Polars threads, file already in the OS cache, one fresh process per run, median of 3 runs unless stated.

---

## R1. Processing engine and pass structure

- **Decision**: Polars lazy query, run once with the streaming engine. One pass reads every line, validates and splits it, and produces two outputs at the same time: per-campaign totals (in memory, 50 rows) and rejected lines (streamed to a temp file).
- **Rationale**: Measured on the real 1 GB file: 1.61 s and 1.55 GB peak private memory for the query; about 2.2 s for the whole process including Python start and Polars import (SC-002 target: < 5 s). Earlier runs of the same design: 3 GB → 4.2 s / 1.7 GB, 6 GB → 8.7 s / 1.7 GB, so time is linear and memory flat (SC-003, SC-004).
- **Alternatives considered**:
  - *Three passes* (regex pass → typed pass skipping row ids → diagnostics pass): reads the file 2–3 times and depends on two different parsers numbering rows the same way. Rejected.
  - *`collect_batches` + running totals merged in Python*: re-implements what the streaming `group_by` already does, with more code. Rejected.
  - *Plain Python line loop*: correct but roughly 10× slower; kept only as the test reference engine (R9).

## R2. How lines are read

- **Decision** (revised during implementation, see "Revision" below): first pick a **separator byte that does not occur anywhere in the file** (`choose_separator`: one `mmap.find` per candidate, normally a single scan for `\x1f`; candidates are the ASCII control bytes that can never be part of a valid row), then `pl.scan_csv(path, has_header=False, skip_rows=1, separator=<that byte>, quote_char=None, schema={"line": String}, encoding="utf8-lossy", row_index_name="row_idx")`.
  - Because the separator never occurs, every physical line lands whole, byte for byte, in `line`.
  - `row_idx + 2` is the physical line number (header = line 1).
- **Rationale**: Verified on an edge-case file:

  | Input line | Result |
  |---|---|
  | blank line | `line = null`, numbering unchanged |
  | lone `\r` inside a line | kept in `line` (fails the regex → rejected) |
  | invalid UTF-8 byte | replaced by `�` in that row only (→ `INVALID_ENCODING`) |
  | stray `\x1f` (anywhere, including at the end of a line) | kept in `line` (fails the regex → rejected) |
  | CRLF / LF endings | line ending removed |

- **Alternatives considered**:
  - *`scan_csv` with a single `line` column*: a stray `\x1f` raises "more fields than defined" and **fails the whole run**; with `truncate_ragged_lines` alone, the rest of the line is silently dropped, so a line like `valid-row\x1fjunk` would be **accepted**. Rejected.
  - *`pl.scan_lines`* (new in Polars 2.x): exact lines, but one invalid UTF-8 byte raises `ComputeError: invalid utf8` and fails the whole run, which breaks the per-row `INVALID_ENCODING` requirement. Rejected.
  - *Typed `scan_csv` with `ignore_errors=True`*: silently turns bad values into nulls and coerces formats (e.g. accepts `" 12"` or `1e3` in some types), against "reject, never fix". Rejected.
  - *`scan_csv` with separator `\x1f` plus an `overflow` column* (`truncate_ragged_lines`, `missing_columns="insert"`): the first design. Found during implementation: a line **ending** in `\x1f` gives `overflow = null` exactly like a normal line (and with `empty_string_is_null=False` a missing column becomes `""`, so the two cases still look the same), so `valid-row\x1f` would be **accepted**. Rejected.
- **Revision cost**: the separator scan takes ~0.47 s on the 1 GB file (page cache); measured whole-process time stays ~2.9 s (target < 5 s). If every candidate byte occurs in the file (not a CSV export), the run stops with exit 1.

## R3. Validation and field splitting

- **Decision**: one regex, defined once in `validation.py`, used by Polars (`str.extract_groups`) for accept/split and by Python (`re.fullmatch`) for classification and the reference engine:

  ```
  ^(?P<campaign_id>[A-Za-z0-9_-]+),[0-9]{4}-[0-9]{2}-[0-9]{2},(?P<impressions>[0-9]{1,15}),(?P<clicks>[0-9]{1,15}),(?P<spend_int>[0-9]{1,15})(?:\.(?P<spend_frac>[0-9]{1,2}))?,(?P<conversions>[0-9]{1,15})$
  ```

  Logic rule applied after the cast: `clicks <= impressions` (clarification Q1: conversions may exceed clicks).
- **Rationale**: One regex both checks and splits, so there is no second parse. `{1,15}` keeps every single value far inside Int64. Verified in Polars 2.2 and Python 3.12:
  - Named groups must be written `(?P<name>…)`: both engines accept it; `(?<name>…)` works in Polars but raises `unknown extension` in Python `re`.
  - `[0-9]`, not `\d`: Python `re.fullmatch(r"\d", "٣")` is true (Unicode digit); `[0-9]` rejects it. Rust `\d` is Unicode-aware too.
  - Python uses `re.fullmatch` (Python `$` also matches before a trailing `\n`); Polars uses the `^…$` anchors.
  - A unit test compiles the shared constant in both engines and checks they accept/reject the same hand-written lines.
- **Alternatives considered**: casting with `strict=False` and checking nulls (cannot tell "empty" from "abc" from overflow, and accepts formats like `+5`); several smaller regexes (more passes over the string column). Rejected.

## R4. Money and number representation

- **Decision**: spend parsed to **Int64 cents** (`spend_int * 100 + spend_frac right-padded to 2 digits`); all four totals summed as **Int128** (`cast(pl.Int128).sum()` inside the `group_by`).
- **Rationale**: Cents are exact and fast. Polars Int64 `sum` wraps silently: 10,000 × 999,999,999,999,999 returned −8,446,744,073,709,561,616 with no error; Int128 returned the exact 9,999,999,999,999,990,000 and converts to a Python `int`. Cost measured on 50M rows × 4 columns: 0.11 s → 0.16 s (≈ 0.02 s per GB of input).
- **Alternatives considered**: `Decimal(18,2)` (unstable in Polars, conflicts with "keep all decimals"); Float64 (inexact); Int64 sums with an overflow check (extra code, still a silent-wrap risk if the check is ever removed). Rejected.

## R5. Collecting rejected rows without breaking streaming

- **Decision**: the rejected branch of the plan ends in `sink_csv(tmp_path, lazy=True)` and is executed together with the totals branch in one `pl.collect_all([totals, sink], engine="streaming")`.
- **Rationale**: Measured memory (peak private) for 1 GB / 3 GB input:

  | Way of collecting rejected rows | 1 GB | 3 GB |
  |---|---|---|
  | `sink_csv(lazy=True)` in `collect_all` | 1.49 GB | 1.70 GB |
  | list of `row_idx` inside the `group_by` | 4.12 GB | 9.90 GB |
  | second in-memory frame in `collect_all` | 3.93 GB | 10.9 GB |

- **Alternatives considered**: the two in-memory variants above (memory grows with file size). Rejected.

## R6. Reason codes, detail text and the trailing blank line

- **Decision**: Polars only decides *accepted vs rejected*. Python reads the (normally tiny) rejected temp file line by line and calls `validation.classify(line)` to get the first matching code and a detail. The final row of the file being blank is dropped from the rejected set at this stage (spec edge case). Rejected rows are written to `rejected_rows.csv` as they are classified (streaming).
- **Rationale**: Classification needs readable branching logic (count commas, find the first bad field) that is clearer in Python; it only runs on rejected rows.
- **Alternatives considered**: computing codes in Polars with nested `when/then` (hard to read, duplicates the rules). Rejected.

## R7. Metrics, ranking and rounding

- **Decision**: done in Python on the ≤ (number of campaigns) totals rows using exact integers:
  - CTR = `Fraction(clicks, impressions)`, CPA = `Fraction(spend_cents, conversions * 100)`.
  - Rank by the exact `Fraction`, then `campaign_id`.
  - Round half-up with integer arithmetic: `round_half_up(n, d, places) = (2 * n * 10**places + d) // (2 * d)` for n ≥ 0, d > 0, then format with the fixed number of decimals.
- **Rationale**: No float anywhere, so ties and half-way cases are exact and identical across machines. The table is tiny (50 rows), so speed is irrelevant.
- **Alternatives considered**: Polars `round` on Float64 (binary float, not half-up); `decimal.Decimal` division (needs a precision context; integer formula is simpler and exact). Rejected.

## R8. Threads, chunk size and import order

- **Decision**: `--threads` default `min(8, os.cpu_count() or 1)`, exported as `POLARS_MAX_THREADS` before `polars` is first imported (the CLI module imports the pipeline module lazily after parsing arguments). `--chunk-size` sets `pl.Config.set_streaming_chunk_size(n)` (exists in 2.2) when given; default leaves Polars' choice.
- **Rationale**: Polars fixes its thread pool at import time. 8 threads was fast in all measurements; the `min` avoids using more threads than a small machine or a container CPU limit allows.
- **Alternatives considered**: always 8 (too many on small machines); `os.cpu_count()` (22 here; not measured to be faster). Final values to be confirmed by the benchmark grid.

## R9. Testing approach

- **Decision**: pytest + hypothesis.
  - Table-driven unit tests for `validation.classify` (hand-written line → code), independent of both engines.
  - A **pure-Python reference engine** in `tests/` (standard library only, `csv`-free line loop, uses `validation.py` and exact ints) compared to the Polars engine on hypothesis-generated mixed valid/invalid files: same totals, same rejected `(line_number, error_type)` pairs.
  - A test that the shared regex compiles in Python `re` **and** in Polars, and that both accept/reject the same hand-written lines (guards R3).
  - Golden test on the README example; overflow test (Int128); chunk sizes 3 / 1,000 / 1,000,000 give identical bytes.
- **Rationale**: The reference engine shares `validation.py`, so a rule bug would hit both; the hand-written table catches that.
- **Alternatives considered**: comparing against pandas/DuckDB (adds dependencies, still not independent of rule bugs). Rejected.

## R10. Atomic output, interruption and peak memory

- **Decision**:
  - Every output is written to a temp file in the output folder (`.<name>.tmp-<pid>`), then `os.replace` → final name (atomic on the same volume, Windows and Linux). The Polars rejected sink also writes into the output folder (same volume).
  - A `finally` block removes all temp files; on Ctrl+C the CLI prints one line and exits 130.
  - Peak memory: `psutil.Process().memory_info().peak_pagefile` (peak private bytes) on Windows; `resource.getrusage(RUSAGE_SELF).ru_maxrss` on Linux/macOS.
- **Rationale**: Meets FR-017 (complete or nothing) and FR-019 (peak memory in the summary) on both the dev machine and the Docker image.
- **Ctrl+C (verified in implementation)**: the interrupt is handled as soon as the running Polars step returns: on the 1 GB file the process exited with 130 within 0.4-1.1 s of Ctrl+Break, with no output or temp files left. No worker thread is needed. On Windows, Ctrl+Break is mapped to the same clean stop. All three output files are staged as temp files and renamed only at the very end, so an interrupt before that changes nothing in the output folder.

## R11. Spreadsheet formula injection in `rejected_rows.csv`

- **Decision**: if `raw_line` or `detail` starts with `=`, `+`, `-`, `@`, tab or carriage return, prefix it with a single quote `'` when writing (OWASP CSV-injection guidance); all fields written through Python's `csv` writer (proper quoting). `raw_line` truncated to 1,000 characters with a `…[truncated]` marker.
- **Rationale**: Rejected lines are arbitrary input text and the file is likely to be opened in Excel.
- **Alternatives considered**: no escaping (risk); escaping every field (changes normal lines needlessly). Rejected.

## R12. Packaging, tooling and delivery

- **Decision**: Python 3.12; dependencies pinned in `pyproject.toml` + `uv.lock` (runtime: `polars==2.2.*`, `psutil`; dev: `pytest`, `hypothesis`, `ruff`, `mypy`). `aggregator.py` at the project root is a thin entry point so `python aggregator.py --input … --output …` works without installing. Dockerfile on `python:3.12-slim`; GitHub Actions runs ruff, mypy and pytest.
- **Rationale**: Matches the challenge README command and deliverables; pinning protects against Polars API changes (already seen between 1.x and 2.x: a `schema` can no longer rename the header).
- **Alternatives considered**: `src/` layout (needs install or path tweaks for `python aggregator.py`); Poetry (uv already on the machine and faster). Rejected.
