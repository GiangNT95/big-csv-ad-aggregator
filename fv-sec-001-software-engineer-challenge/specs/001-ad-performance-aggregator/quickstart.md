# Quickstart & Validation: Ad Performance Aggregator

**Feature**: [spec.md](./spec.md) | **CLI contract**: [contracts/cli.md](./contracts/cli.md) | **File formats**: [contracts/output-files.md](./contracts/output-files.md)

Runnable checks that prove the feature works end to end. Commands are for PowerShell on Windows; the Docker section works anywhere.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- The dataset unzipped: `ad_data.csv.zip` → `ad_data.csv` (~1 GB)

## Setup

```powershell
cd fv-sec-001-software-engineer-challenge
uv sync                      # creates .venv with pinned dependencies
.\.venv\Scripts\Activate.ps1
```

## V1. Full dataset (User Story 1, SC-001, SC-002)

```powershell
Measure-Command { python aggregator.py --input D:\ad_data.csv\ad_data.csv --output results\ } | Select TotalSeconds
```

Expected:
- Exit code 0; `results\` holds `top10_ctr.csv`, `top10_cpa.csv`, `rejected_rows.csv` (header only).
- Summary: 26,843,544 rows, 0 rejected, 50 campaigns considered.
- Total time < 5 s and peak memory < 2 GB on the reference laptop.
- `pytest tests/integration/test_full_dataset.py` (opt-in, needs the file path in `AD_DATA_CSV`) confirms the reports equal the reference engine's output.

## V2. README example (User Story 1, scenario 2)

```powershell
python aggregator.py --input tests\fixtures\readme_example.csv --output $env:TEMP\agg_readme
Get-Content $env:TEMP\agg_readme\top10_ctr.csv
```

Expected: exactly the example in [contracts/output-files.md](./contracts/output-files.md#top10_ctrcsv) (CMP001 `26000,640,93.70,27,0.0246,3.47`).

## V3. Bad rows (User Story 2, SC-005)

```powershell
python aggregator.py --input tests\fixtures\mixed_invalid.csv --output $env:TEMP\agg_mixed
Import-Csv $env:TEMP\agg_mixed\rejected_rows.csv | Format-Table
```

Expected: one rejected row per planted case with the code and line number listed in the fixture's companion `mixed_invalid.expected.csv`; the row with conversions > clicks is **not** rejected; totals equal the sum of valid rows only.

## V4. Failure handling (User Story 3, SC-006)

| Command | Expected exit | Expected effect |
|---|---|---|
| `--input missing.csv --output out` | 1 | `error: input file not found` |
| `--input tests\fixtures --output out` | 1 | `error: input path is a folder` |
| `--input tests\fixtures\empty.csv --output out` | 1 | `error: input file is empty` |
| `--input tests\fixtures\wrong_header.csv --output out` | 1 | `error: wrong header` |
| `--input …\readme_example.csv --output …\readme_example.csv` | 2 | `error: output path is a file` |
| `--input tests\fixtures\all_invalid.csv --output out` | 0 | header-only top10 files + warning |
| `--input tests\fixtures\mostly_invalid.csv --output out --max-error-rate 0.5` | 1 | only `rejected_rows.csv` written; old `top10_*.csv` removed |
| `--threads 0` | 1 | usage message |
| Ctrl+C during the full-dataset run | 130 | `interrupted`, no temp or partial files in `results\` |

Check the exit code with `$LASTEXITCODE` after each command. In no case may a Python traceback appear.

## V5. Settings do not change results (User Story 4, SC-007)

```powershell
foreach ($c in 3, 1000, 1000000) { python aggregator.py --input tests\fixtures\mixed_invalid.csv --output "$env:TEMP\agg_c$c" --chunk-size $c }
foreach ($t in 1, 4, 8) { python aggregator.py --input tests\fixtures\mixed_invalid.csv --output "$env:TEMP\agg_t$t" --threads $t }
```

Expected: all `top10_*.csv` and `rejected_rows.csv` files are byte-identical (`Get-FileHash`).

## V6. Automated tests

```powershell
ruff check . ; mypy ad_aggregator ; pytest -q
```

Expected: all pass. Covers every reason code, rounding/ties, Int128 overflow, line-ending/BOM/encoding variants, every exit code, chunk-size invariance, and Polars vs reference engine equivalence on generated data.

## V7. Benchmark (SC-003, SC-004)

```powershell
python benchmarks\make_files.py --source D:\ad_data.csv\ad_data.csv --out $env:TEMP\agg_bench   # 1/3/6 GB + 1% dirty
python benchmarks\run_benchmark.py --files $env:TEMP\agg_bench --report benchmarks\results.md
```

Expected: `benchmarks\results.md` lists median time and peak memory per file size, thread count and chunk size, plus the plain-read baseline and machine/version info; peak memory < 2 GB for all sizes and < 25 % growth from 1 GB to 6 GB; 6 GB time ≤ 7 × 1 GB time. Delete `$env:TEMP\agg_bench` afterwards (~10 GB).

## V8. Docker

```bash
docker build -t ad-aggregator .
docker run --rm -v "$PWD/data:/data" -v "$PWD/results:/results" ad-aggregator --input /data/ad_data.csv --output /results
```

Expected: same `top10_*.csv` bytes as V1.
