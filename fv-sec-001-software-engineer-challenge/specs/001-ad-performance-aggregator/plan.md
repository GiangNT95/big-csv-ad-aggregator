# Implementation Plan: Ad Performance Aggregator

**Branch**: `001-ad-performance-aggregator` (work currently on `main`; no branch hook configured) | **Date**: 2026-12-17 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-ad-performance-aggregator/spec.md` (with 4 clarifications, session 2026-12-17)

## Summary

A Python CLI (`python aggregator.py --input … --output …`) that aggregates a ~1 GB ad export per campaign and writes the top 10 by CTR and by lowest CPA, plus a report of rejected rows.

Technical approach (see [research.md](./research.md)):

- **One streaming Polars pass** reads each line as raw text (R2), validates and splits it with one shared regex (R3), parses spend to integer cents and sums all totals as Int128 (R4).
- **Two outputs from one `collect_all`**: per-campaign totals in memory, and rejected lines streamed to a temp file with `sink_csv` (R5).
- **Python then does the small, exact work**: classifies the rejected lines into reason codes (R6), computes CTR/CPA as `Fraction`, ranks, rounds half-up with integer arithmetic (R7), and publishes all files atomically (R10).

Measured with this design on the real 1 GB file: **1.61 s query / ~2.2 s whole process, 1.55 GB peak private memory** (targets: < 5 s, < 2 GB).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: `polars==2.2.*` (streaming engine), `psutil` (peak memory). Dev: `pytest`, `hypothesis`, `ruff`, `mypy`. Managed with `uv` (`pyproject.toml` + `uv.lock`).

**Storage**: Files only: input CSV; output folder with `top10_ctr.csv`, `top10_cpa.csv`, `rejected_rows.csv`; temp files in the output folder during a run.

**Testing**: pytest (unit + integration), hypothesis (generated mixed valid/invalid files), pure-Python reference engine in `tests/`.

**Target Platform**: Windows 11 (reference laptop) and Linux (Docker `python:3.12-slim`, GitHub Actions `ubuntu-latest`).

**Project Type**: CLI tool (single project).

**Performance Goals**: 1 GB in < 5 s end to end on the reference laptop (measured ~2.2 s); linear time scaling (6 GB ≤ 7 × 1 GB; measured 5.8×).

**Constraints**: peak private memory < 2 GB for 1–6 GB inputs and < 25 % growth from 1 GB to 6 GB (measured 1.49 → 1.71 GB); exact integer arithmetic end to end; never repair data; no tracebacks; atomic outputs.

**Scale/Scope**: 26.8M rows / 50 campaigns in the provided file; tested up to 161M rows (6 GB). ~8 small modules, ~1 entry script.

No `NEEDS CLARIFICATION` items remain: all were settled in the design discussion, the spec clarifications, or verified by experiment in research (R2, R3, R4, R5, R8).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is still the unfilled template, so there are **no ratified project gates**. Until `/speckit-constitution` is run, the plan is checked against the principles the spec itself makes binding:

| Interim gate (source) | Pre-research | Post-design | Evidence |
|---|---|---|---|
| Reject, never repair data (FR-008) | ✅ | ✅ | Regex accept/reject only; no `ignore_errors`/coercion (R2, R3) |
| Exact results, no float, no overflow (FR-011, FR-014, FR-015) | ✅ | ✅ | Cents + Int128 + `Fraction` + integer half-up (R4, R7) |
| Bounded memory at any file size (FR-005, SC-003) | ✅ | ✅ | Streaming engine + `sink_csv` for rejects; measured flat (R1, R5) |
| One place for validation rules (FR-010) | ✅ | ✅ | `validation.py` regex used by Polars, classifier and reference engine (R3, R9) |
| No tracebacks, defined exit codes, atomic files (FR-003, FR-017, FR-021) | ✅ | ✅ | Top-level handler + temp-and-replace (R10, contracts/cli.md) |
| Independent verification (FR-022, FR-023) | ✅ | ✅ | Hand-written rule table + reference engine + cross-engine regex test (R9) |
| Simplicity: no code without a requirement | ✅ | ✅ | 8 small modules, no frameworks, 2 runtime deps |

Result: **PASS** (no violations; Complexity Tracking not needed).

## Project Structure

### Documentation (this feature)

```text
specs/001-ad-performance-aggregator/
├── plan.md              # This file
├── research.md          # Phase 0: decisions + measurements
├── data-model.md        # Phase 1: records, rules, lifecycle
├── quickstart.md        # Phase 1: end-to-end validation guide
├── contracts/
│   ├── cli.md           # options, exit codes, stderr messages
│   └── output-files.md  # input format + 3 output CSV formats
├── checklists/
│   └── requirements.md  # spec quality checklist
└── tasks.md             # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (project root: `fv-sec-001-software-engineer-challenge/`)

```text
aggregator.py                  # entry point: `python aggregator.py ...` → ad_aggregator.cli.main()
ad_aggregator/
├── __init__.py
├── cli.py                     # argparse (exit 1 on usage errors), sets POLARS_MAX_THREADS, then imports pipeline;
│                              #   top-level error handler → message + exit code; Ctrl+C → 130
├── errors.py                  # InputError (→1), OutputError (→2), ErrorRateExceeded (→1)
├── preflight.py               # input file checks + exact header (BOM/CRLF tolerant); output folder checks
├── validation.py              # LINE_PATTERN (shared regex), HEADER, ErrorCode enum, classify(line) → (code, detail)
├── pipeline.py                # Polars lazy plan: read lines → extract/cast → split valid/rejected
│                              #   → collect_all([totals, sink_csv(rejected)], engine="streaming")
├── metrics.py                 # CampaignSummary, Fraction CTR/CPA, ranking, round_half_up, formatting
├── report.py                  # atomic writer (temp + os.replace), rejected_rows streaming writer (csv-injection guard,
│                              #   truncation), top10 writers, removal of stale top10 files
└── summary.py                 # RunSummary, peak memory (psutil / getrusage), stderr summary text

tests/
├── conftest.py                # fixture-file builders, tmp output folders, CLI runner (subprocess)
├── reference_engine.py        # pure-Python line loop using validation.py + exact ints (test-only)
├── fixtures/                  # readme_example.csv, mixed_invalid.csv (+ .expected.csv), all_invalid.csv,
│                              #   mostly_invalid.csv, empty.csv, wrong_header.csv, (edge-byte files are built in tests via conftest)
├── unit/
│   ├── test_validation.py     # hand-written line → code table; regex compiles & agrees in re and Polars
│   ├── test_metrics.py        # half-up boundaries, ties, None CTR/CPA, < 10 campaigns
│   ├── test_report.py         # atomic publish, csv-injection prefix, truncation, stale-file removal
│   └── test_preflight.py      # each input/output check
└── integration/
    ├── test_pipeline.py       # README golden, Int128 overflow, line numbering with blank lines/\x1f/bad bytes
    ├── test_equivalence.py    # hypothesis: Polars engine == reference engine (totals + rejected rows)
    ├── test_settings.py       # chunk sizes 3 / 1,000 / 1,000,000 and threads 1 / 4 / 8 → identical bytes
    ├── test_cli.py            # every exit code, messages, no traceback, max-error-rate, all-invalid, Ctrl+C
    └── test_full_dataset.py   # opt-in via AD_DATA_CSV: real 1 GB file vs reference engine

benchmarks/
├── make_files.py              # build 1/3/6 GB copies and a 1 GB file with ~1 % planted bad rows
├── run_benchmark.py           # one process per run, 3 runs, median; time + peak private / working set; baseline
└── results.md                 # generated report (machine, versions, tables)

results/                       # committed: top10_ctr.csv, top10_cpa.csv (+ rejected_rows.csv) for the provided dataset
pyproject.toml, uv.lock        # pinned deps; ruff + mypy + pytest config
Dockerfile                     # python:3.12-slim, uv sync --frozen, ENTRYPOINT ["python", "aggregator.py"]
.github/workflows/ci.yml       # ruff, mypy, pytest on ubuntu-latest and windows-latest
README.md                      # setup, run, libraries, time + peak memory (1 GB), design decisions, known limits
PROMPTS.md                     # raw prompts, unedited
```

**Structure Decision**: single flat package `ad_aggregator/` next to `aggregator.py` (no `src/` layout) so the challenge's exact command `python aggregator.py --input … --output …` works without installing the package. Modules follow the run lifecycle in [data-model.md §6](./data-model.md#6-run-lifecycle): preflight → pipeline → validation/classify → metrics → report → summary. `polars` is imported only by `pipeline.py` (and tests), so `cli.py` can set the thread count first. The existing challenge `README.md` is replaced by the solution README; its task text moves under a "Challenge" heading at the end.

## Key Design Points (for `/speckit-tasks`)

1. **Import order**: `cli.py` must not import `pipeline` (or anything importing `polars`) at module level.
2. **Line numbering is the contract**: `line_number = row_idx + 2`; covered by tests with blank lines, lone `\r`, `\x1f` and bad bytes (R2).
3. **Rejected rows never stay in memory in Polars**: only `sink_csv(lazy=True)` inside `collect_all` (R5); Python classifies them in a streaming read.
4. **Trailing blank line**: dropped during classification only when it is the last line (data-model §4).
5. **Error-rate stop**: publish `rejected_rows.csv`, delete stale `top10_*.csv`, exit 1 (FR-026).
6. **Ctrl+C**: verify responsiveness during `collect_all` first; fall back to running it in a worker thread if needed (R10 open risk).
7. **Separator choice** (revised R2): the reader uses a byte absent from the file, so `raw_line` is always the exact original line; no known truncation limit remains.

## Complexity Tracking

No constitution violations to justify.
