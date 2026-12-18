# Contract: Input and Output Files

**Feature**: [spec.md](../spec.md) | **Data model**: [data-model.md](../data-model.md)

All output files: UTF-8 without BOM, comma-separated, `\n` line endings, header row always present, written atomically (temp file + rename).

## Input: ad export CSV

- First line exactly `campaign_id,date,impressions,clicks,spend,conversions` (a UTF-8 BOM and `\r\n` / `\n` ending are tolerated on this line).
- Data lines must match the strict format in [data-model.md §2](../data-model.md#2-ad-record-parsed-valid); any other line is rejected, never repaired.
- No quoting is supported (a `"` makes the line invalid).

## `top10_ctr.csv`

```text
campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
```

- Up to 10 rows: campaigns with total impressions > 0, highest exact CTR first, ties by `campaign_id` ascending.
- `total_*` counts: plain integers, no separators. `total_spend`: 2 decimals. `CTR`: 4 decimals. `CPA`: 2 decimals, **empty** if total conversions = 0. Rounding half-up.

Example (README rows):

```text
campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
CMP001,26000,640,93.70,27,0.0246,3.47
CMP002,16500,270,59.00,9,0.0164,6.56
CMP003,5000,60,15.00,3,0.0120,5.00
```

## `top10_cpa.csv`

Same columns and formatting as `top10_ctr.csv`.

- Up to 10 rows: campaigns with total conversions > 0, lowest exact CPA first, ties by `campaign_id` ascending.

Example (README rows):

```text
campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA
CMP001,26000,640,93.70,27,0.0246,3.47
CMP003,5000,60,15.00,3,0.0120,5.00
CMP002,16500,270,59.00,9,0.0164,6.56
```

## `rejected_rows.csv`

```text
line_number,error_type,detail,raw_line
```

- One row per rejected input line, in file order; header only if none.
- `line_number`: physical line in the input (header = 1).
- `error_type`: one of `INVALID_ENCODING`, `MISSING_COLUMNS`, `EXTRA_COLUMNS`, `EMPTY_VALUE`, `INVALID_FORMAT`, `LOGIC_INCONSISTENT`.
- `raw_line`: original text, quoted per RFC 4180 when needed, max 1,000 characters plus `…[truncated]`, prefixed with `'` when it starts with `=`, `+`, `-`, `@`, tab or CR.

Example:

```text
line_number,error_type,detail,raw_line
7,LOGIC_INCONSISTENT,clicks (20) > impressions (10),"CMP001,2025-01-01,10,20,1.00,1"
8,MISSING_COLUMNS,"expected 6 fields, found 4","CMP001,2025-01-01,10,5"
9,EXTRA_COLUMNS,"expected 6 fields, found 7","CMP001,2025-01-01,10,5,1.5,1,"
10,INVALID_FORMAT,"impressions: not a plain integer (""1e3"")","CMP001,2025-01-01,1e3,5,1.5,1"
11,INVALID_FORMAT,"spend: more than 2 decimals (""1.555"")","CMP001,2025-01-01,100,5,1.555,1"
```
