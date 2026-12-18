# Ad Performance Aggregator

A command-line tool that reads a large advertising export (~1 GB, 26.8M rows), aggregates it per
campaign, and writes the **top 10 campaigns by highest CTR** and **by lowest CPA**. Any row that does
not match the standard export format is rejected and logged with a reason code, never repaired.

| | 1 GB dataset (26,843,544 rows, 50 campaigns) |
|---|---|
| Processing time (whole process, 8 threads) | **2.73 s** |
| Peak memory (private bytes) | **1.50 GB**, 1.87 GB for a 6 GB input |
| Result files | [results/top10_ctr.csv](results/top10_ctr.csv), [results/top10_cpa.csv](results/top10_cpa.csv), [results/rejected_rows.csv](results/rejected_rows.csv) |

Reference machine: Intel Core Ultra 9 185H (16 cores / 22 threads), 31.5 GB RAM, Windows 11, Python 3.12.16, Polars 2.2.0. Full numbers: [benchmarks/results.md](benchmarks/results.md).

## Setup

Python 3.12. Dependencies are pinned in `pyproject.toml` / `uv.lock`.

```bash
# with uv (recommended)
uv sync                       # creates .venv with the exact locked versions
source .venv/bin/activate     # Windows: .venv\Scripts\activate

# or with pip
python -m venv .venv && source .venv/bin/activate
pip install "polars==2.2.*" "psutil>=7.2,<8"            # runtime
pip install pytest hypothesis ruff mypy                 # development
```

Unzip the dataset first: `unzip ad_data.csv.zip` → `ad_data.csv`.

## How to run

```bash
python aggregator.py --input ad_data.csv --output results/
```

| Option | Default | Meaning |
|---|---|---|
| `--input PATH` | required | CSV export to process |
| `--output DIR` | required | Folder for the output files (created if missing) |
| `--threads N` | `min(8, CPU count)` | Parallel workers |
| `--chunk-size ROWS` | engine default | Rows per streaming chunk; never changes results |
| `--max-error-rate R` | no limit | Stop with exit code 1 if rejected rows ÷ data rows > R (0..1) |

Progress, the run summary, warnings and errors go to **stderr**; stdout stays empty. Example summary:

```text
checking input: ad_data.csv
processing rows (8 threads)...
writing output files to results
Processed 26,843,544 rows in 2.0 s (peak memory 1.4 GB)
  valid:    26,843,544
  rejected: 0 (0.00%)
    INVALID_ENCODING 0 | MISSING_COLUMNS 0 | EXTRA_COLUMNS 0 | EMPTY_VALUE 0 | INVALID_FORMAT 0 | LOGIC_INCONSISTENT 0
Wrote results/top10_ctr.csv, results/top10_cpa.csv, results/rejected_rows.csv
```

### Exit codes

| Code | Meaning | Output folder afterwards |
|---|---|---|
| 0 | Success (also when every row is rejected: header-only top-10 reports + a warning) | 3 complete files |
| 1 | Bad input: missing file, folder instead of file, empty file, binary file, wrong header, input would be overwritten, invalid options, or rejected-row rate above `--max-error-rate` | Unchanged, except after `--max-error-rate`: only a new `rejected_rows.csv`, old top-10 reports removed |
| 2 | Processing or output error: output path is a file, folder cannot be created or written, disk full, unexpected failure | Unchanged |
| 130 | Interrupted (Ctrl+C, or Ctrl+Break on Windows) | Unchanged |

No error ever prints a Python traceback: each one is a single `error: …` line.

### Docker

```bash
docker build -t ad-aggregator .
docker run --rm -v "$PWD:/data" ad-aggregator --input /data/ad_data.csv --output /data/results
```

## Output files

**`top10_ctr.csv`** and **`top10_cpa.csv`** (the "top-10 reports"):

```text
campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
```

- CTR = total clicks ÷ total impressions; CPA = total spend ÷ total conversions.
- `top10_ctr.csv`: highest CTR first; campaigns with 0 impressions are excluded.
- `top10_cpa.csv`: lowest CPA first; campaigns with 0 conversions are excluded (their CPA cell is empty elsewhere).
- Rounding is half-up: `total_spend` 2 decimals, `CTR` 4 decimals, `CPA` 2 decimals.
- Ranking uses the **exact, unrounded** values; ties are broken by `campaign_id`. This matters here: almost
  every campaign's CTR rounds to `0.0275`, so ordering by the printed value would be meaningless.

**`rejected_rows.csv`**: one row per rejected input line, in file order (header only if none):

```text
line_number,error_type,detail,raw_line
7,INVALID_FORMAT,"impressions: not a plain integer (""1e3"")","CMP001,2025-01-01,1e3,5,1.5,1"
```

`line_number` is the physical line in the input (header = line 1). `raw_line` is the exact original text,
shortened to 1,000 characters, and prefixed with `'` if it starts with `=`, `+`, `-`, `@`, tab or CR so a
spreadsheet shows it as text instead of running it as a formula.

## Validation rules

A data row is accepted only if it matches the standard export exactly:

| Field | Rule |
|---|---|
| `campaign_id` | letters, digits, `_` or `-` |
| `date` | `YYYY-MM-DD` digits (format only; the date does not affect any output) |
| `impressions`, `clicks`, `conversions` | 1-15 plain digits (no sign, spaces, decimals or exponent) |
| `spend` | 1-15 digits, optionally `.` + 1-2 digits |
| logic | `clicks ≤ impressions` (conversions may exceed clicks: view-through conversions) |

Every other row is rejected with the **first** matching reason code:

| Order | Code | When |
|---|---|---|
| 1 | `INVALID_ENCODING` | the line has bytes that are not valid UTF-8 |
| 2 | `MISSING_COLUMNS` | fewer than 6 fields (including a blank line) |
| 3 | `EXTRA_COLUMNS` | more than 6 fields |
| 4 | `EMPTY_VALUE` | a field is empty |
| 5 | `INVALID_FORMAT` | a field breaks its rule, contains a control character, or the header is repeated |
| 6 | `LOGIC_INCONSISTENT` | clicks > impressions |

A single blank line at the very end of the file is ignored. Duplicate rows (same campaign and date) are
counted: the challenge defines no unique key.

## Libraries used

| Library | Why |
|---|---|
| [Polars](https://pola.rs) 2.2 | Multi-threaded streaming CSV engine: reads, validates and aggregates in one pass with bounded memory |
| [psutil](https://github.com/giampaolo/psutil) | Peak memory of the process for the run summary (Windows) |
| Python standard library | `fractions` (exact ratios), `csv`, `argparse`, `mmap`, `re` |
| pytest, hypothesis | Tests, including property-based tests against a reference engine |
| ruff, mypy (strict) | Lint, format and type checks |

## Design decisions

1. **One streaming pass.** Each line is read once as raw text, checked and split by one regex, converted,
   and routed to two outputs of the same Polars plan: per-campaign totals (50 rows in memory) and rejected
   lines (streamed to disk with `sink_csv`). Collecting rejected rows in memory instead made memory grow
   with the file (10 GB for a 3 GB input in early tests), so they are never kept in Polars.
2. **Lines are read whole, byte for byte.** Before reading, the tool picks a separator byte that does not
   occur anywhere in the file (normally `\x1f`, found with one fast `mmap` scan, ~0.5 s per GB). Every
   physical line then lands in one column, so line numbers are exact and `raw_line` is the original text.
   Simpler readers were tested and rejected: a single stray `\x1f` either failed the whole run or let a
   broken line through as valid; `scan_lines` fails the whole run on one invalid UTF-8 byte.
3. **Strict: reject, never fix.** A typed CSV read with `ignore_errors` silently turns bad values into
   nulls or accepts formats like `+5`. Instead one regex, defined once in `ad_aggregator/validation.py`,
   decides; Python and Polars compile the same pattern (`[0-9]` not `\d`, which matches non-ASCII digits).
4. **Exact numbers everywhere.** Spend is parsed to integer cents; totals are summed as **Int128**
   (Polars Int64 sums wrap around silently: 10,000 × 999,999,999,999,999 came back negative); CTR and CPA
   are exact fractions rounded half-up with integer arithmetic. No float is used anywhere.
5. **Output files are complete or absent.** All three files are written as temp files in the output
   folder and renamed only at the very end; Ctrl+C or any failure before that leaves the folder as it was.
6. **Threads.** `POLARS_MAX_THREADS` is set before Polars is imported (it fixes its pool at import).
   Default `min(8, CPU count)`: it keeps peak memory under 2 GB up to a 6 GB input. 16 threads were
   ~15-27 % faster in the benchmark but used 2.2-2.9 GB, so they are an opt-in (`--threads 16`).

## Tests

```bash
pytest -m "not slow"                                   # fast suite (~30 s)
pytest                                                 # + real Ctrl+C on a 300 MB file
AD_DATA_CSV=ad_data.csv pytest -m slow tests/integration/test_full_dataset.py   # real dataset vs reference
ruff check . && ruff format --check . && mypy
```

- `tests/reference_engine.py`: a deliberately simple standard-library engine; a hypothesis property test
  checks the Polars engine gives the same totals and the same rejected rows on generated messy files.
- `tests/unit/test_validation.py`: hand-written line → reason-code table, independent of both engines.
- `tests/unit/test_regex_engines.py`: the shared regex behaves identically in Python and Polars.
- Exact README example, Int128 overflow, half-up boundaries and ties, line endings / BOM / bad bytes,
  every exit code, and byte-identical output across thread counts and chunk sizes.

## Benchmark

Median of 3 runs, whole process, warm OS cache. Peak memory = private bytes.

| Input | 4 threads | **8 threads (default)** | 16 threads | 22 threads |
|---|---|---|---|---|
| 1 GB (26.8M rows) | 3.47 s / 0.92 GB | **2.73 s / 1.50 GB** | 2.30 s / 2.18 GB | 2.43 s / 2.56 GB |
| 3 GB (80.5M rows) | 8.98 s / 1.05 GB | **6.78 s / 1.61 GB** | 5.12 s / 2.92 GB | 5.11 s / 4.14 GB |
| 6 GB (161M rows) | 17.55 s / 1.09 GB | **11.73 s / 1.87 GB** | 8.61 s / 2.88 GB | 8.41 s / 4.01 GB |

- **Time grows linearly** with file size (6 GB takes 4.3x the 1 GB time) and **memory stays almost flat**
  (1.50 → 1.87 GB at 8 threads), because the per-campaign state is 50 rows and rejected lines go to disk.
- **More threads trade memory for speed.** 16 threads are ~15-27 % faster but need 2.2-2.9 GB; past 16
  (this CPU's core count) there is no gain. 8 is the default to stay under 2 GB; use `--threads 16` when
  memory is not a concern.
- **Validation costs ~1.6 s per GB** over a plain typed read without any checks (1.10 s for 1 GB). That is
  the price of reading every line as raw text and checking it with a regex.
- A dirty 1 GB file (1 % rejected rows, every reason code) takes 3.61 s / 1.56 GB.
- `--chunk-size` changes time by less than 0.5 s and memory not at all; the default is kept.

Reproduce: `python benchmarks/make_files.py --source ad_data.csv --out <folder>` (≈ 11 GB) then
`python benchmarks/run_benchmark.py --files <folder> --report benchmarks/results.md`.

## Verification

The checks in [specs/001-ad-performance-aggregator/quickstart.md](specs/001-ad-performance-aggregator/quickstart.md),
run on 2026-12-17 on the reference machine:

| Check | Result |
|---|---|
| V1 full dataset | exit 0 in ~2-3 s, 0 rows rejected; output equals the independent reference engine (`test_full_dataset.py`) and `results/` |
| V2 README example | `CMP001,26000,640,93.70,27,0.0246,3.47` as in the challenge |
| V3 bad rows | all 15 planted bad lines rejected with the expected line number and code; conversions > clicks accepted |
| V4 failures | every case gives the expected exit code (1, 2, 0 with warning, 130 on Ctrl+C) and a one-line message, no traceback |
| V5 settings | byte-identical output for chunk sizes 3 / 1,000 / 1,000,000 and 1 / 4 / 8 threads |
| V6 tests | 157 passed; ruff, ruff format and mypy (strict) clean |
| V7 benchmark | SC-002, SC-003, SC-004 pass (see [Benchmark](#benchmark)) |
| V8 Docker | checked on 2026-12-18 (Docker Desktop on Windows): image builds, all 3 output files are byte-identical to `results/`, a missing input gives exit 1. Processing the 1 GB file took **8.7-9.2 s** with the file bind-mounted from a Windows folder (`-v D:\...:/data`), against 2.0 s natively, because every read crosses Docker Desktop's file sharing between Windows and its Linux VM. With the file in a Docker volume it took **1.3-1.4 s**. To avoid the slowdown on Windows or macOS, copy the file into a Docker volume first or run the tool directly with Python |

## Known limits

- If every candidate separator byte (ASCII control characters) occurs somewhere in the file, the run stops
  with exit code 1 instead of guessing. A real export contains none of them.
- `raw_line` in `rejected_rows.csv` is cut at 1,000 characters (marked `…[truncated]`).
- `date` is checked for format only (`2025-02-30` is accepted); it does not affect any output.
- Peak memory grows with `--threads`: above 8 threads it can exceed 2 GB (see [Benchmark](#benchmark)).

## Project structure

```text
aggregator.py            entry point
ad_aggregator/
  cli.py                 options, exit codes, run lifecycle, Ctrl+C
  preflight.py           input / output checks before processing
  validation.py          the export format: regex, reason codes, classify()
  pipeline.py            the single streaming Polars pass (only module importing polars)
  metrics.py             exact CTR / CPA, ranking, half-up formatting
  report.py              atomic output files, rejected-rows writer
  summary.py             progress, run summary, peak memory
  errors.py              error types → exit codes
tests/                   unit + integration tests, reference engine, fixtures
benchmarks/              file generator, benchmark runner, results.md
results/                 output for the provided dataset
specs/001-ad-performance-aggregator/   spec, plan, research, data model, contracts, tasks (Spec Kit)
PROMPTS.md               prompts used with the AI assistant
```

---

# Challenge

The original challenge description follows, unchanged except that its headings are one level lower.

## FV-SEC001 - Software Engineer Challenge — Ad Performance Aggregator

### Introduction
This is a data processing challenge for Developer candidates applying to our company.  
You will work with a large CSV dataset (~1GB) containing advertising performance records.

The goal is to evaluate your ability to write clean code, handle large datasets efficiently, optimize performance/memory usage, and design a robust data-processing workflow.

---

### Input Data

#### Download the Dataset

1. Download the `ad_data.csv.zip` file from this repository folder
2. Unzip it to get the `ad_data.csv` file (~1GB)
3. Use this CSV file for your solution

```bash
# Example: Unzip the file
unzip ad_data.csv.zip
```

#### CSV Schema

| Column         | Type      | Description |
|----------------|-----------|-------------|
| campaign_id    | string    | Campaign ID |
| date           | string    | Date in `YYYY-MM-DD` format |
| impressions    | integer   | Number of impressions |
| clicks         | integer   | Number of clicks |
| spend          | float     | Advertising cost (USD) |
| conversions    | integer   | Number of conversions |

#### Example:

| campaign_id | date       | impressions | clicks | spend | conversions |
|-------------|------------|-------------|--------|-------|-------------|
| CMP001      | 2025-01-01 | 12000       | 300    | 45.50 | 12          |
| CMP002      | 2025-01-01 | 8000        | 120    | 28.00 | 4           |
| CMP001      | 2025-01-02 | 14000       | 340    | 48.20 | 15          |
| CMP003      | 2025-01-01 | 5000        | 60     | 15.00 | 3           |
| CMP002      | 2025-01-02 | 8500        | 150    | 31.00 | 5           |

---

## 🎯 Task Requirements

You must build a **console application (CLI)** in any programming language (Python, NodeJS, Go, Java, Rust, etc.) that processes the CSV file and produces aggregated analytics.

---

### 1. Aggregate data by `campaign_id`

For each `campaign_id`, compute:

- `total_impressions`
- `total_clicks`
- `total_spend`
- `total_conversions`
- `CTR` = total_clicks / total_impressions  
- `CPA` = total_spend / total_conversions  
  - If conversions = 0, ignore or return `null` for CPA

---

### 2. Generate two result lists

#### **A. Top 10 campaigns with the highest CTR**

Output as CSV format.

**Expected output format (`top10_ctr.csv`):**

| campaign_id | total_impressions | total_clicks | total_spend | total_conversions | CTR    | CPA   |
|-------------|-------------------|--------------|-------------|-------------------|--------|-------|
| CMP042      | 125000            | 6250         | 12500.50    | 625               | 0.0500 | 20.00 |
| CMP015      | 340000            | 15300        | 30600.25    | 1530              | 0.0450 | 20.00 |
| CMP008      | 890000            | 35600        | 71200.75    | 3560              | 0.0400 | 20.00 |
| CMP023      | 445000            | 15575        | 31150.00    | 1557              | 0.0350 | 20.00 |
| CMP031      | 670000            | 20100        | 40200.50    | 2010              | 0.0300 | 20.00 |

#### **B. Top 10 campaigns with the lowest CPA**

Output as CSV format. Exclude campaigns with zero conversions.

**Expected output format (`top10_cpa.csv`):**

| campaign_id | total_impressions | total_clicks | total_spend | total_conversions | CTR    | CPA   |
|-------------|-------------------|--------------|-------------|-------------------|--------|-------|
| CMP007      | 450000            | 13500        | 13500.00    | 1350              | 0.0300 | 10.00 |
| CMP019      | 780000            | 23400        | 23400.00    | 2340              | 0.0300 | 10.00 |
| CMP033      | 290000            | 8700         | 10440.00    | 870               | 0.0300 | 12.00 |
| CMP012      | 560000            | 16800        | 21840.00    | 1680              | 0.0300 | 13.00 |
| CMP025      | 320000            | 9600         | 13440.00    | 960               | 0.0300 | 14.00 |

---

### 3. Technical Requirements

- The file is large (~1GB).  
   **Your solution must handle large datasets efficiently with good performance and memory optimization.**
- The program should be runnable via CLI, for example: `python aggregator.py --input ad_data.csv --output results/`

---

## 📬 Submission Instructions

Please submit your **GitHub repository link** via email to: **backoffice@flinters.vn**

Your repository should include:

1. **Source code** in a GitHub repository  
2. Output result files:
   - `top10_ctr.csv`
   - `top10_cpa.csv`
3. A **README.md** including:
   - Setup instructions  
   - How to run the program  
   - Libraries used  
   - Processing time for the 1GB file  
   - Peak memory usage (if measured)
4. *(Optional but recommended)*  
   - Dockerfile  
   - Benchmark logs  
5. **(If used) `PROMPTS.md`** — see [AI Coding Assistants](#-ai-coding-assistants) section below

---

### ✅ Code Quality Expectations

Please write your code carefully. We expect:

- **Correct results** — output must match expected values precisely
- **Clean, readable code** — meaningful names, consistent style, no dead code or commented-out blocks
- **Error handling** — handle missing files, malformed rows, and edge cases gracefully
- **Performance awareness** — the input is ~1GB; your solution must be memory-efficient
- **Tests** — include tests to verify your solution's correctness
- **Documented decisions** — briefly explain non-obvious choices in your README


---

### 🤖 AI Coding Assistants

**We encourage you to use AI coding assistants** such as GitHub Copilot, Claude (Cursor AI, Cline), ChatGPT, or any other AI tools you prefer!

#### **If you use AI coding assistants:**
Please include a **`PROMPTS.md`** file in the root of your repository. This helps us understand:
- How you break down problems
- Your communication with AI tools
- Your problem-solving approach

**Requirements for `PROMPTS.md`:**
- Must be a file named exactly `PROMPTS.md` (no other format accepted)
- Paste your prompts **as-is** — raw, unedited, exactly as you typed them
- Do **not** clean up, polish, or rewrite your prompts before submitting

This is **not mandatory** but **highly valued** as it demonstrates your ability to effectively leverage modern development tools.

---

Good luck, and happy coding!
