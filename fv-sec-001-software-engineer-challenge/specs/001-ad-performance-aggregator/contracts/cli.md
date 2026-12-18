# Contract: Command-Line Interface

**Feature**: [spec.md](../spec.md) | **Data model**: [data-model.md](../data-model.md)

## Synopsis

```text
python aggregator.py --input PATH --output DIR [--threads N] [--chunk-size ROWS] [--max-error-rate RATE]
python aggregator.py --help
```

## Options

| Option | Required | Type / range | Default | Meaning |
|---|---|---|---|---|
| `--input PATH` | yes | existing file | — | CSV export to process |
| `--output DIR` | yes | folder path | — | Where reports are written; created if missing |
| `--threads N` | no | integer ≥ 1 | `min(8, CPU count)` | Parallel workers (sets `POLARS_MAX_THREADS` before the engine loads) |
| `--chunk-size ROWS` | no | integer ≥ 1 | engine default | Rows per streaming chunk; never changes results (SC-007) |
| `--max-error-rate RATE` | no | number, 0 ≤ RATE ≤ 1 | no limit | Stop with exit 1 if rejected rows ÷ data rows > RATE |

Invalid option values (missing required option, unknown option, `--threads 0`, `--max-error-rate 1.5`, non-numbers) → usage message on stderr, **exit 1**.

## Exit codes

| Code | Meaning | Files left in the output folder |
|---|---|---|
| 0 | Success (including "every row rejected", with a warning) | `top10_ctr.csv`, `top10_cpa.csv`, `rejected_rows.csv`, all complete |
| 1 | Bad input: missing file, folder instead of file, empty file, not text, wrong header, input would be overwritten by a report, invalid options, error rate above `--max-error-rate` | Nothing changed, **except** the error-rate case: new complete `rejected_rows.csv`, old `top10_*.csv` removed |
| 2 | Processing or output error: output path is a file, folder cannot be created/written, disk full, unexpected engine failure | Nothing changed (temp files removed) |
| 130 | Interrupted (Ctrl+C) | Nothing changed (temp files removed) |

## Streams

- **stdout**: nothing (reserved; keeps the tool pipe-friendly).
- **stderr**: progress, summary, warnings and errors. Never a Python traceback.

### Error message format (one line)

```text
error: <what is wrong> (<path or value>)
```

Examples:

```text
error: input file not found (D:\data\missing.csv)
error: input path is a folder, expected a file (D:\data)
error: input file is empty (D:\data\empty.csv)
error: wrong header, expected "campaign_id,date,impressions,clicks,spend,conversions" (got "id,date,impr,clicks,spend,conv")
error: rejected-row rate 62.50% is above --max-error-rate 50.00%; see results\rejected_rows.csv
error: cannot write to output folder (results\): Permission denied
interrupted, no output files written
```

### Progress format (stderr)

One line as each phase starts (FR-018):

```text
checking input: D:\ad_data.csv\ad_data.csv
processing rows (8 threads)...
writing output files to results\
```

### Summary format (success, stderr)

```text
Processed 26,843,544 rows in 2.2 s (peak memory 1.5 GB)
  valid:    26,843,544
  rejected: 0 (0.00%)
    INVALID_ENCODING 0 | MISSING_COLUMNS 0 | EXTRA_COLUMNS 0 | EMPTY_VALUE 0 | INVALID_FORMAT 0 | LOGIC_INCONSISTENT 0
Wrote results\top10_ctr.csv, results\top10_cpa.csv, results\rejected_rows.csv
```

When rows are rejected, up to 10 samples follow the per-code counts:

```text
  samples:
    line 7  LOGIC_INCONSISTENT  clicks (20) > impressions (10)
    line 8  MISSING_COLUMNS     expected 6 fields, found 4
```

When every data row is rejected:

```text
warning: every data row was rejected; top-10 reports contain only the header
```

Exact wording may be refined during implementation; the elements (counts, codes, samples, time, peak memory, output paths) are the contract.
