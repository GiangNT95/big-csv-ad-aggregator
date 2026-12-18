# PROMPTS.md

Prompts sent to the AI coding assistant (Claude Code, in VS Code), in order, pasted as-is and unedited.
Slash commands (`/speckit-*`) are GitHub Spec Kit commands; the four single-letter replies answer the
questions asked by `/speckit-clarify`.

---

## 1

```text
read D:\recruitment\fv-sec-001-software-engineer-challenge\README.md
As a senior deloper and solutiono architecture, review this is my plan, then let me know any thing I miss
1. general: 
-  build a CLI: python aggregator.py --input D:\ad_data.csv\ad_data.csv --output results/
- should have a argumant in that CLI to setup batch size and thread for processing
- exit code 0 = success, 1 = bad input, 2 = processing error
2. acceptance creteria:
a. should use Polars scan_csv() and read the file in chunks with collect_batches(chunk_size=batch_size), never load the whole file
b. should set a default for thread with this variable POLARS_MAX_THREADS, In my opinion, it should be 8
c. should have a schema like this schema = {"campaign_id": pl.String, "impressions": pl.Int64, "clicks": pl.Int64,
          "spend": pl.Decimal(18, 2), "conversions": pl.Int64} with ignore_errors=true, truncate_ragged_lines=True, , quote_char=None, row_index_name="row_idx"
d. should not read the date column
e. for validate: 


       principle: the CSV must come from a standard export. any row that does not match the format is removed and logged, never fixed
   e1. before processing: check the file exists, is not empty, and the header is exactly campaign_id,date,impressions,clicks,spend,conversions (handle BOM and CRLF)
   e2. pass 1 (format check): read each line as one string (separator="\x1f", quote_char=None, row_index_name="row_idx") and match it against one strict regex:
       ^[A-Za-z0-9_-]+,\d{4}-\d{2}-\d{2},\d+,\d+,\d+(\.\d+)?,\d+\r?$
       any line that does not match is invalid (wrong column count, trailing comma, empty value, spaces, sign, scientific notation, letters, decimals in integer columns, bad date format...). record the row_idx of invalid lines
   e3. pass 2 (aggregation): read with the schema in (c). in each batch skip the row_idx found in pass 1. a row is also invalid if a number overflows Int64 (becomes null), clicks > impressions, or conversions > clicks. aggregate only the valid rows
   e4. diagnostics (only if there are invalid rows, read-only): read the invalid lines again as raw strings with polars (filter by row_idx), classify each one in python with validation.py to get the exact error code (count the commas to tell MISSING_COLUMNS from EXTRA_COLUMNS), write it to rejected_rows.csv
   e5. error codes, checked in this order (a row gets the first one that matches):
       MISSING_COLUMNS (< 5 commas), EXTRA_COLUMNS (> 5 commas), EMPTY_VALUE, INVALID_FORMAT, NUMBER_OVERFLOW, LOGIC_INCONSISTENT (clicks > impressions or conversions > clicks)
   e6. the regex and all rules should live in one module (validation.py)
   e7. build a pure python reference engine (standard library only, reads the file line by line, uses validation.py). it is only used by the tests to check the polars engine

3. 

aggregation
- each batch -> group_by campaign_id and sum impressions, clicks, spend, conversions (partial aggregate) -> merge into running totals
- merge the sums, never the ratios. compute CTR and CPA only once at the end
- spend: keep all decimals, sum exactly, round only when writing the output
- CTR = total_clicks / total_impressions (null if impressions = 0)
- CPA = total_spend / total_conversions (null if conversions = 0

4. output
- top10_ctr.csv: top 10 highest CTR
- top10_cpa.csv: top 10 lowest CPA, exclude campaigns with 0 conversions
- columns: campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
- round with ROUND_HALF_UP: total_spend 2 decimals, CTR 4 decimals, CPA 2 decimals, empty cell for null CPA
- rank by the unrounded values, break ties by campaign_id
- rejected_rows.csv: line_number (row_idx + 2), error_type, detail, raw_line. write it as a stream, not in memory
- console log: progress, total / valid / recovered / rejected rows, count per error code, up to 10 sample errors, elapsed time

5. error handling
- handle missing files, malformed rows, and edge cases gracefully: never show a python traceback to the user, always a clear message and the right exit code
- input errors (exit code 1): file not found, path is a folder, file is empty, wrong header, file is not utf-8 text
- output errors (exit code 2): output folder cannot be created or written, disk full
- malformed rows: never stop the program, remove the row, log it to rejected_rows.csv and continue
- if every row is invalid: still write the output files (header only) and log a clear warning
- optional --max-error-rate (e.g. 0.5): if the invalid row rate is higher, stop with exit code 2, because the export is probably broken
- Ctrl+C: stop cleanly with a short message, never leave half-written output files (write to a temp file, then rename)

6. test
- generate unit tests that cover all the main cases based on the points above: correctness of totals / CTR / CPA / ranking / rounding, every error code, edge cases, error handling, CLI
- must include: polars engine and python reference engine give the same totals and the same rejected rows on random data mixed with invalid rows
- must include: results are the same with any batch size (e.g. 3, 1000, 1000000)
7. benchmark
- measure time and peak private memory for threads 4 / 8 / 12 / 22 x file size, and batch size 500k / 1M / 5M at 8 threads
- one process per run, measure warm and cold cache, record machine specs and python / polars versions
- write results to benchmarks/results.md and the README
```

## 2

```text
1.1 Benchmark a single-pass regex operation on 1GB and 3GB files(measuring execution time, RAM usage, and using 8 threads) and let me know it
```

## 3

```text
Try it again with a 6GB test file and show result for me
```

## 4

```text
yes, delete the test files,
go ahead with your suggestion, change my iead, and give me a update, don't implement
```

## 5

```text
Spend becomes Int64 cents (int * 100 + fraction padded to 2 digits). This is exact and fast, and replaces Decimal(18,2), which conflicted with "keep all decimals" and is unstable in Polars.
=> {1,15} digits rules out Int64 overflow for single values only, totals can still overflow. so cast impressions, clicks, spend_cents and conversions to Int128 inside the group_by sum.
```

## 6

```text
give me the full updated plan with all changes
```

## 7

```text
/speckit-specify
```

## 8

```text
let's try it again, I revert .specifiy
```

## 9

```text
/speckit-clarify
```

## 10

```text
B
```

## 11

```text
A
```

## 12

```text
b
```

## 13

```text
a
```

## 14

```text
/speckit-plan
```

## 15

```text
/speckit-tasks
```

## 16

```text
/speckit-analyze
```

## 17

```text
yes, fix the 5 medium issues
```

## 18

```text
/speckit-implement
```
