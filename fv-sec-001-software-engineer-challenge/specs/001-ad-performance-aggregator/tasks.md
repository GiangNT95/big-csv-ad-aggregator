---

description: "Task list for the Ad Performance Aggregator"
---

# Tasks: Ad Performance Aggregator

**Input**: Design documents from `specs/001-ad-performance-aggregator/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/cli.md](./contracts/cli.md), [contracts/output-files.md](./contracts/output-files.md), [quickstart.md](./quickstart.md)

**Tests**: Required by the spec (FR-022 automated tests, FR-023 reference-engine equivalence). In each story, write the tests first and confirm they fail before implementing.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: User story the task belongs to (US1–US4)
- Field citations use `data-model.md` → `Entity.field` (e.g. `Ad record.clicks`); the canonical rule is in data-model.md, not repeated here

## Path Conventions

Single flat project at `fv-sec-001-software-engineer-challenge/` (see plan.md → Structure Decision): `aggregator.py`, `ad_aggregator/`, `tests/`, `benchmarks/`, `results/` at the project root.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project skeleton, pinned dependencies, test harness

- [X] T001 Create the folder and file skeleton from plan.md → Source Code: `aggregator.py` (calls `ad_aggregator.cli.main()` and exits with its return code), `ad_aggregator/__init__.py`, empty `tests/unit/`, `tests/integration/`, `tests/fixtures/`, `benchmarks/`
- [X] T002 Create `pyproject.toml` for Python 3.12 with runtime deps `polars==2.2.*` and `psutil`, dev deps `pytest`, `hypothesis`, `ruff`, `mypy`, plus ruff/mypy/pytest config (testpaths `tests`, marker `slow`); run `uv lock` to produce `uv.lock`
- [X] T003 [P] Update `.gitignore` with `.venv/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.hypothesis/`, `*.tmp-*` temp outputs (keep existing `ad_data.csv` and `generator` entries)
- [X] T004 [P] Create `tests/conftest.py` with helpers: `write_input(tmp_path, lines, newline="\r\n", bom=False, final_newline=True, raw_bytes=None)` that writes the header + given lines, an `out_dir` fixture, and `run_cli(*args, timeout=...)` that runs `python aggregator.py` in a subprocess and returns `(exit_code, stdout, stderr)`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared rules, error types, atomic file writing and the CLI shell that every story builds on

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T005 [P] Create `ad_aggregator/errors.py`: base `AggregatorError(message, exit_code)`, `InputError` (exit 1), `OutputError` (exit 2), `ErrorRateExceeded` (exit 1), per contracts/cli.md → Exit codes
- [X] T006 [P] Create `ad_aggregator/validation.py` constants: `HEADER`, `LINE_PATTERN` (research R3, `(?P<name>…)` groups) encoding data-model.md → `Ad record.campaign_id`, `Ad record.date`, `Ad record.impressions`, `Ad record.clicks`, `Ad record.spend_cents` (source groups `spend_int` / `spend_frac`), `Ad record.conversions`; `ErrorCode` enum with the 6 codes in priority order from data-model.md → `Rejected row.error_type`; compiled Python pattern used only with `re.fullmatch`
- [X] T007 [P] Write `tests/unit/test_regex_engines.py`: `LINE_PATTERN` compiles in Python `re` and in Polars `str.extract_groups`, and both accept/reject the same ~30 hand-written lines (valid, `٣` digit, `\d`-only cases, trailing `\n`, 16 digits, 3-decimal spend, quoted field, spaces, signs, `1e3`)
- [X] T008 Create `ad_aggregator/report.py` with `atomic_write(final_path)` context manager: writes to `.<name>.tmp-<pid>` in the same folder, `os.replace` on success, deletes the temp on any exception, converts `OSError` (permission, disk full) to `OutputError`; plus `remove_temp_files(folder)` (research R10)
- [X] T009 [P] Write `tests/unit/test_report.py` (atomic part): success publishes the file; an exception inside the block leaves no final file and no temp; an existing final file is untouched when writing fails; permission error becomes `OutputError`
- [X] T010 Create `ad_aggregator/cli.py` shell: argparse for all options in contracts/cli.md → Options with range checks, `ArgumentParser.error` overridden to print usage and exit 1; sets `POLARS_MAX_THREADS` from `--threads` (default `min(8, os.cpu_count() or 1)`) **before** any import of `ad_aggregator.pipeline`; `main(argv=None) -> int` wraps the run in a handler that maps `AggregatorError` → `error: …` + its exit code, `KeyboardInterrupt` → `interrupted, no output files written` + 130, any other exception → one-line `error: unexpected failure: …` + 2 (data-model.md → `Run summary.exit_code`); never prints a traceback

**Checkpoint**: `python aggregator.py --help` works; `pytest tests/unit` passes for T007 and T009

---

## Phase 3: User Story 1 - Get the top campaign reports from a large export (Priority: P1) 🎯 MVP

**Goal**: `python aggregator.py --input … --output …` writes exact `top10_ctr.csv` and `top10_cpa.csv` in one streaming pass

**Independent Test**: Run on `tests/fixtures/readme_example.csv` and compare both files byte-for-byte with contracts/output-files.md examples; run on the 1 GB dataset and get 50 campaigns in < 5 s (quickstart V1, V2)

### Tests for User Story 1 ⚠️ (write first, must fail)

- [X] T011 [P] [US1] Create `tests/fixtures/readme_example.csv`: header + the 5 README rows (CMP001–CMP003), CRLF endings
- [X] T012 [P] [US1] Write `tests/unit/test_metrics.py`: `round_half_up` at exact half-way points for 2 and 4 decimals; CTR None when impressions 0 and CPA None when conversions 0 (data-model.md → `Campaign summary.ctr`, `Campaign summary.cpa`); ranking ties broken by `campaign_id`; CTR list excludes None, CPA list excludes zero conversions; fewer than 10 campaigns; cents formatting (`7` → `0.07`, `12345` → `123.45`)
- [X] T013 [P] [US1] Write `tests/integration/test_pipeline.py` (totals part): README rows give the totals in contracts/output-files.md; 10,000 rows of `999999999999999` impressions give exactly `9999999999999990000` and the totals dtype is Int128; a row with conversions > clicks is accepted and counted
- [X] T014 [P] [US1] Write `tests/integration/test_cli.py` (US1 part): README fixture → exit 0, `top10_ctr.csv` and `top10_cpa.csv` byte-equal to contracts/output-files.md examples; two runs produce identical bytes; stderr has no `Traceback`

### Implementation for User Story 1

- [X] T015 [US1] Create `ad_aggregator/pipeline.py`: lazy reader exactly as research R2 producing data-model.md → `Input line.row_idx`, `Input line.line`, `Input line.overflow`; `str.extract_groups(LINE_PATTERN)` and casts to `Ad record.impressions`, `Ad record.clicks`, `Ad record.conversions` (Int64) and `Ad record.spend_cents`; accept rule from data-model.md §2 (`Ad record.clicks` ≤ `Ad record.impressions`, conversions not compared); totals branch `group_by(campaign_id)` with `cast(pl.Int128).sum()` for `Campaign summary.total_impressions`, `Campaign summary.total_clicks`, `Campaign summary.total_spend_cents`, `Campaign summary.total_conversions` and `pl.len()` for `Campaign summary.rows`; rejected branch selects `row_idx, line, overflow` into `sink_csv(rejected_tmp, lazy=True)`; `run(input, rejected_tmp, chunk_size)` executes both with one `pl.collect_all(..., engine="streaming")` and returns plain Python rows (research R1, R4, R5)
- [X] T016 [P] [US1] Create `ad_aggregator/metrics.py`: `CampaignSummary` dataclass covering data-model.md → `Campaign summary.campaign_id` … `Campaign summary.cpa`; exact `Fraction` CTR/CPA; `top_ctr(summaries, 10)`, `top_cpa(summaries, 10)`; integer `round_half_up(n, d, places)`; `format_row()` per data-model.md §3 → Output formatting (research R7)
- [X] T017 [US1] Add `write_top10(path, rows)` to `ad_aggregator/report.py` using `atomic_write`, header and number formats from contracts/output-files.md → `top10_ctr.csv`
- [X] T018 [P] [US1] Create `ad_aggregator/summary.py`: `RunSummary` with data-model.md → `Run summary.total_rows`, `Run summary.valid_rows`, `Run summary.elapsed_seconds`, `Run summary.peak_memory_bytes`; `peak_memory_bytes()` via `psutil` `peak_pagefile` on Windows and `resource.getrusage(...).ru_maxrss` elsewhere; `progress(message)` that prints one line to stderr per contracts/cli.md → Progress format; `print_summary()` to stderr in the contracts/cli.md → Summary format
- [X] T019 [US1] Wire the success path in `ad_aggregator/cli.py`, printing a progress line as each phase starts (checking input, processing rows, writing output files; FR-018): import `pipeline` after thread setup → run with the rejected temp file inside the output folder → build summaries → `write_top10` for both reports → print summary; always remove the rejected temp file in `finally`

**Checkpoint**: T012–T014 pass; quickstart V1 and V2 succeed (rejected rows are counted but `rejected_rows.csv` arrives in US2)

---

## Phase 4: User Story 2 - Bad rows are rejected and explained, never silently fixed (Priority: P2)

**Goal**: Every rejected line appears in `rejected_rows.csv` with exact line number, the first matching reason code and a readable detail; totals use valid rows only

**Independent Test**: Run on `tests/fixtures/mixed_invalid.csv` and compare `rejected_rows.csv` with `mixed_invalid.expected.csv`; Polars engine equals the reference engine on generated data (quickstart V3, V6)

### Tests for User Story 2 ⚠️ (write first, must fail)

- [X] T020 [P] [US2] Create `tests/fixtures/mixed_invalid.csv` and `tests/fixtures/mixed_invalid.expected.csv` (`line_number,error_type`): valid rows plus one line per case — missing column, trailing comma, empty value, letters, `+5`, ` 12`, `1e3`, `1.0` in a count, `1.555` spend, 16-digit count, `2025-1-01` date, quoted field, repeated header, clicks > impressions, a blank line mid-file, a valid conversions > clicks row (must **not** be listed), and a trailing blank last line (must **not** be listed)
- [X] T021 [P] [US2] Write `tests/unit/test_validation.py`: hand-written table line → (`ErrorCode`, detail substring) for every code and every `INVALID_FORMAT` reason in data-model.md §4, including priority order (e.g. a line with too few fields **and** letters → `MISSING_COLUMNS`), `�` → `INVALID_ENCODING`, `\x1f` inside a field → `INVALID_FORMAT` "control character" with commas after the `\x1f` counted, lone CR → `INVALID_FORMAT`, header line → `INVALID_FORMAT` "header repeated"
- [X] T022 [P] [US2] Create `tests/reference_engine.py`: standard-library-only engine that reads the file as bytes line by line, decodes each line with `errors="replace"`, applies `validation` rules and exact int sums, and returns `(totals_by_campaign, [(line_number, error_type)])` (FR-023)
- [X] T023 [US2] Extend `tests/integration/test_pipeline.py` with line-numbering cases built via `write_input(raw_bytes=…)`: blank lines, lone `\r`, `\x1f` (one, two, and at the end of a valid row — must be rejected), invalid UTF-8 byte, UTF-8 BOM, LF vs CRLF, no final newline — each rejected line reports `row_idx + 2` equal to its physical line (data-model.md → `Rejected row.line_number`)
- [X] T024 [US2] Write `tests/integration/test_equivalence.py`: hypothesis strategy generating files of valid rows mixed with each invalid kind (and random line endings); run the engine **in-process** (`pipeline.run` + `report.write_rejected_rows` into `tmp_path`, no subprocess, so each example avoids a Polars import) and assert totals and rejected `(line_number, error_type)` pairs match `tests/reference_engine.py` exactly; plus one fixed case that runs the full CLI on a generated file and compares the same way
- [X] T025 [US2] Extend `tests/unit/test_report.py` with rejected-row writing: RFC 4180 quoting of commas/quotes, `'` prefix for lines starting with `= + - @`, tab or CR, truncation at 1,000 chars with `…[truncated]` (data-model.md → `Rejected row.raw_line`), header-only file when there are no rejects

### Implementation for User Story 2

- [X] T026 [US2] Implement `classify(line) -> (ErrorCode, detail) | None` in `ad_aggregator/validation.py` on the exact original line (data-model.md §4 → Whole line), following the ordered table in data-model.md §4 (data-model.md → `Rejected row.error_type`, `Rejected row.detail`); details name the field and reason as in contracts/output-files.md → `rejected_rows.csv` example
- [X] T027 [US2] Add `write_rejected_rows(raw_tmp, out_path, last_row_idx)` to `ad_aggregator/report.py`: stream-read the Polars sink file with the `csv` module, drop a blank line only when it is the file's last line (data-model.md §4 Special case), classify each row, build data-model.md → `Rejected row.line_number` and `Rejected row.raw_line` (injection guard + truncation, research R11), write through `atomic_write`; return per-code counts and the first 10 rows
- [X] T028 [US2] Extend `ad_aggregator/summary.py` with data-model.md → `Run summary.rejected_rows`, `Run summary.rejected_by_code` (all 6 codes, zeros included), `Run summary.error_rate`, `Run summary.samples`; print per-code counts and samples per contracts/cli.md
- [X] T029 [US2] Wire into `ad_aggregator/cli.py`: after the pipeline, call `write_rejected_rows`, compute `total_rows = valid + rejected` (trailing blank excluded), pass counts to the summary; `rejected_rows.csv` is always written

**Checkpoint**: T020–T025 pass; quickstart V3 matches the expected file; US1 tests still pass

---

## Phase 5: User Story 3 - Clear failures and safe interruption (Priority: P3)

**Goal**: Every failure gives one clear line and the documented exit code; no traceback, no partial or stale report files

**Independent Test**: Run every row of quickstart V4 and check message, `$LASTEXITCODE` and the output folder contents

### Tests for User Story 3 ⚠️ (write first, must fail)

- [X] T030 [P] [US3] Create fixtures `tests/fixtures/empty.csv` (0 bytes), `tests/fixtures/wrong_header.csv`, `tests/fixtures/all_invalid.csv` (header + only invalid rows), `tests/fixtures/mostly_invalid.csv` (header + ~70 % invalid rows)
- [X] T031 [P] [US3] Write `tests/unit/test_preflight.py`: missing path, folder path, empty file, binary file (NUL bytes), wrong header, header with BOM and CRLF accepted, output path is an existing file, output folder created when missing, input path equal to a report path inside the output folder
- [X] T032 [US3] Extend `tests/integration/test_cli.py` with every row of quickstart V4: exit codes 1/2/0/1 and messages from contracts/cli.md; `--threads 0` and `--max-error-rate 1.5` → exit 1; all-invalid → header-only top10 files + warning + exit 0; `--max-error-rate 0.5` on `mostly_invalid.csv` with pre-existing `top10_*.csv` → exit 1, new `rejected_rows.csv`, old top10 files removed; output folder left without temp files in every case; stderr never contains `Traceback`; plus a **fast in-process** exit-130 test that monkeypatches `ad_aggregator.pipeline.run` to raise `KeyboardInterrupt` and asserts `main([...])` returns 130, prints `interrupted, no output files written` and leaves no `.tmp-*` files (runs in CI; T033 stays the slow end-to-end check)
- [X] T033 [US3] Add an interruption test to `tests/integration/test_cli.py` (marker `slow`): generate a large input (~300 MB) in `tmp_path`, start the CLI, send Ctrl+C (`CTRL_C_EVENT` / `CTRL_BREAK_EVENT` with a new process group on Windows, `SIGINT` elsewhere) after 0.5 s, assert exit 130 and no report or temp files

### Implementation for User Story 3

- [X] T034 [US3] Create `ad_aggregator/preflight.py`: `check_input(path)` (exists, is file, non-empty, no NUL in first 64 KB, first line equals `HEADER` after removing BOM and `\r\n`) raising `InputError`; `check_output(folder, input_path)` (create if missing, must be a folder, write probe via `atomic_write`, input must not be one of the 3 report paths) raising `OutputError` / `InputError`, messages per contracts/cli.md
- [X] T035 [US3] Add `remove_stale_reports(folder)` to `ad_aggregator/report.py` (deletes only `top10_ctr.csv` and `top10_cpa.csv`) and `write_top10` header-only support
- [X] T036 [US3] Wire into `ad_aggregator/cli.py`: preflight before the pipeline; after classification, if `--max-error-rate` is set and data-model.md → `Run summary.error_rate` exceeds it → keep the published `rejected_rows.csv`, call `remove_stale_reports`, raise `ErrorRateExceeded`; when every data row is rejected → header-only top10 files + `warning:` line, exit 0 (FR-020, FR-026)
- [X] T037 [US3] Make Ctrl+C prompt in `ad_aggregator/pipeline.py` / `ad_aggregator/cli.py`: verify `KeyboardInterrupt` reaches Python during `collect_all`; if it does not, run `collect_all` in a worker thread and wait in the main thread with a short-timeout loop; in all cases remove the sink temp and any `.tmp-*` files before exiting 130 (research R10 open risk)

**Checkpoint**: T030–T033 pass; quickstart V4 table fully green; US1 and US2 tests still pass

---

## Phase 6: User Story 4 - Performance evidence and tuning (Priority: P4)

**Goal**: Tuning options never change results; a reproducible benchmark proves time and memory targets

**Independent Test**: quickstart V5 gives byte-identical files; quickstart V7 produces `benchmarks/results.md` meeting SC-002–SC-004

### Tests for User Story 4 ⚠️ (write first, must fail)

- [X] T038 [P] [US4] Write `tests/integration/test_settings.py`: on `mixed_invalid.csv`, chunk sizes 3 / 1,000 / 1,000,000 and threads 1 / 4 / 8 (each a separate CLI subprocess) produce byte-identical `top10_ctr.csv`, `top10_cpa.csv`, `rejected_rows.csv`
- [X] T039 [P] [US4] Write `tests/unit/test_cli_args.py`: default threads = `min(8, cpu_count)`; `POLARS_MAX_THREADS` is set and `polars` is not yet in `sys.modules` after argument parsing; `--chunk-size 0` → exit 1

### Implementation for User Story 4

- [X] T040 [US4] Apply `--chunk-size` in `ad_aggregator/pipeline.py` via `pl.Config.set_streaming_chunk_size(n)` before `collect_all` (research R8); default leaves Polars' setting
- [X] T041 [P] [US4] Create `benchmarks/make_files.py`: from `--source`, write 1/3/6 GB files (header once + data body repeated) and a 1 GB dirty file with ~1 % planted invalid rows covering every reason code, into `--out`
- [X] T042 [P] [US4] Create `benchmarks/run_benchmark.py`: grid from FR-024 (sizes 1/3/6 GB × threads 4/8/16/22; chunk sizes default/50k/250k/1M at 8 threads; clean vs dirty; plain typed-read baseline), one fresh process per run, 3 runs + median, peak private and peak working set via `psutil`, machine spec + Python/Polars versions; writes `benchmarks/results.md`
- [X] T043 [US4] Run the benchmark on the reference laptop, commit `benchmarks/results.md`, confirm SC-002 (< 5 s), SC-003 (< 2 GB, < 25 % growth) and SC-004 (6 GB ≤ 7 × 1 GB); delete the generated large files afterwards

**Checkpoint**: T038–T039 pass; benchmark report committed with all targets met

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Deliverables required by the challenge README and final validation

- [X] T044 [P] Write `tests/integration/test_full_dataset.py` (marker `slow`, skipped unless `AD_DATA_CSV` is set): CLI output on the real 1 GB file equals the reference engine (SC-001)
- [X] T045 Generate and commit `results/top10_ctr.csv`, `results/top10_cpa.csv`, `results/rejected_rows.csv` from the provided dataset; remove `results/.gitkeep`
- [X] T046 [P] Rewrite `README.md`: setup (uv), how to run, libraries used, processing time and peak memory for the 1 GB file (from `benchmarks/results.md`), design decisions (one streaming pass, raw-line reader, cents + Int128, `Fraction` + half-up, strict reject, conversions > clicks allowed, duplicates counted, date format only, thread default), known limits (`\x1f` truncation in `raw_line`), test instructions; move the original challenge text under a "Challenge" heading at the end
- [X] T047 [P] Create `Dockerfile` (`python:3.12-slim`, `uv sync --frozen --no-dev`, `ENTRYPOINT ["python", "aggregator.py"]`) and `.dockerignore` (exclude `.venv`, data files, `specs/`, caches)
- [X] T048 [P] Create `.github/workflows/ci.yml`: ruff, mypy and `pytest -m "not slow"` on `ubuntu-latest` and `windows-latest` with uv
- [X] T049 [P] Create `PROMPTS.md` with the raw, unedited prompts used in this project, in order
- [X] T050 Run `ruff check .`, `ruff format --check .`, `mypy ad_aggregator` and fix all findings; remove any dead or commented-out code
- [X] T051 Run every check in `specs/001-ad-performance-aggregator/quickstart.md` (V1–V8) and record the outcome in the README

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies
- **Foundational (Phase 2)**: after Setup; **blocks all user stories**
- **US1 (Phase 3)**: after Foundational
- **US2 (Phase 4)**: after Foundational; its CLI wiring (T029) extends the US1 flow (T019), and its equivalence test (T024) runs `pipeline` + `report` in-process plus one full-CLI case
- **US3 (Phase 5)**: after Foundational; T036 extends the flow from T019 and T029 (error-rate check needs rejected counts)
- **US4 (Phase 6)**: after US1 (needs a working CLI); T038 uses the US2 fixture
- **Polish (Phase 7)**: after all stories

### User Story Dependencies

- **US1 (P1)**: independent — delivers both top-10 reports
- **US2 (P2)**: adds detail to US1's rejected temp output; testable on its own via `classify` unit tests and `rejected_rows.csv`
- **US3 (P3)**: preflight and option errors are independent; the error-rate stop needs US2's counts
- **US4 (P4)**: needs the US1 CLI; benchmark is independent of US2/US3 logic

### Within Each User Story

- Tests first, confirmed failing
- `validation` / `metrics` (pure functions) → `pipeline` → `report` → `cli` wiring
- Tasks touching the same file run in ID order (`cli.py`: T010 → T019 → T029 → T036 → T037; `report.py`: T008 → T017 → T027 → T035; `test_cli.py`: T014 → T032 → T033; `test_pipeline.py`: T013 → T023; `test_report.py`: T009 → T025)

### Parallel Opportunities

- Setup: T003, T004
- Foundational: T005, T006, T007, T009 (T008 before T009's run, but both can be written together)
- US1: T011–T014 together; T016 and T018 alongside T015
- US2: T020, T021, T022 together
- US3: T030, T031 together
- US4: T038, T039, T041, T042 together
- Polish: T044, T046, T047, T048, T049 together

---

## Parallel Example: User Story 1

```text
# Tests first, all at once:
Task: "Create tests/fixtures/readme_example.csv"
Task: "Write tests/unit/test_metrics.py"
Task: "Write tests/integration/test_pipeline.py (totals part)"
Task: "Write tests/integration/test_cli.py (US1 part)"

# Then pure modules in parallel with the pipeline:
Task: "Create ad_aggregator/pipeline.py"
Task: "Create ad_aggregator/metrics.py"
Task: "Create ad_aggregator/summary.py"
```

## Parallel Example: User Story 2

```text
Task: "Create tests/fixtures/mixed_invalid.csv + .expected.csv"
Task: "Write tests/unit/test_validation.py"
Task: "Create tests/reference_engine.py"
```

## Parallel Example: User Story 4

```text
Task: "Write tests/integration/test_settings.py"
Task: "Write tests/unit/test_cli_args.py"
Task: "Create benchmarks/make_files.py"
Task: "Create benchmarks/run_benchmark.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup → Phase 2 Foundational
2. Phase 3 (US1): exact top-10 reports from the real file
3. **STOP and VALIDATE**: quickstart V1 + V2 (exact README example, 1 GB in < 5 s)

### Incremental Delivery

1. Setup + Foundational → CLI shell with exit-code handling
2. + US1 → both reports (MVP)
3. + US2 → `rejected_rows.csv` with codes, reference-engine equivalence
4. + US3 → preflight, error-rate stop, interruption safety
5. + US4 → settings invariance and benchmark report
6. Polish → README, Docker, CI, PROMPTS.md, committed results

---

## Notes

- [P] tasks = different files, no dependency on an unfinished task
- Never import `polars` in `cli.py` at module level (plan.md → Key Design Points 1)
- Rejected rows must never be collected in memory inside Polars (research R5)
- Commit after each task or logical group; stop at any checkpoint to validate a story on its own
