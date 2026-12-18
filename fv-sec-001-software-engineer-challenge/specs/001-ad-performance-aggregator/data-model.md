# Data Model: Ad Performance Aggregator

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Research**: [research.md](./research.md)

The tool has no database; these are the in-flight records and output files. File formats as seen by users are in [contracts/output-files.md](./contracts/output-files.md).

---

## 1. Input line (raw)

One physical line of the input file after the header.

| Field | Type | Notes |
|---|---|---|
| `row_idx` | UInt32 | 0-based index of data rows; `line_number = row_idx + 2` (header is line 1) |
| `line` | String or null | Whole line, line ending removed; null for a blank line; invalid UTF-8 bytes become `�` |

## 2. Ad record (parsed, valid)

Produced only from lines that fully match the shared regex (research R3) and pass the logic rule.

| Field | Type | Rule |
|---|---|---|
| `campaign_id` | String | `[A-Za-z0-9_-]+`, case-sensitive |
| `date` | — | `[0-9]{4}-[0-9]{2}-[0-9]{2}`; checked, not stored, calendar validity not checked |
| `impressions` | Int64 | `[0-9]{1,15}` |
| `clicks` | Int64 | `[0-9]{1,15}`, MUST be ≤ `impressions` |
| `spend_cents` | Int64 | from `[0-9]{1,15}(\.[0-9]{1,2})?`: `int_part × 100 + fraction right-padded to 2 digits` (`1.5` → 150, `1.05` → 105, `7` → 700) |
| `conversions` | Int64 | `[0-9]{1,15}`; MAY exceed `clicks` (view-through) |

**Accepted** ⇔ regex full match ∧ `clicks ≤ impressions`. Everything else is a **rejected row**.

## 3. Campaign summary

One per distinct `campaign_id` among valid records.

| Field | Type | Derivation |
|---|---|---|
| `campaign_id` | String | group key |
| `rows` | UInt32 | count of valid records |
| `total_impressions` | Int128 → Python `int` | Σ impressions |
| `total_clicks` | Int128 → Python `int` | Σ clicks |
| `total_spend_cents` | Int128 → Python `int` | Σ spend_cents |
| `total_conversions` | Int128 → Python `int` | Σ conversions |
| `ctr` | `Fraction` or None | `total_clicks / total_impressions`; None if `total_impressions == 0` |
| `cpa` | `Fraction` or None | `total_spend_cents / (total_conversions × 100)`; None if `total_conversions == 0` |

**Ranking**
- CTR report: summaries with `ctr` not None, sorted by `ctr` descending, then `campaign_id` ascending; first 10.
- CPA report: summaries with `total_conversions > 0`, sorted by `cpa` ascending, then `campaign_id` ascending; first 10.

**Output formatting** (half-up, exact integer arithmetic, research R7):

| Column | Format |
|---|---|
| `total_spend` | `cents // 100` + `.` + `cents % 100` as 2 digits |
| `CTR` | ratio rounded half-up to 4 decimals, always 4 digits (`0.0246`) |
| `CPA` | ratio rounded half-up to 2 decimals, always 2 digits; empty when None |

## 4. Rejected row

| Field | Type | Rule |
|---|---|---|
| `line_number` | int | `row_idx + 2` |
| `error_type` | enum | first match, in this order (FR-007) |
| `detail` | String | human-readable, names the field and the reason |
| `raw_line` | String | `line` (exact original text), max 1,000 chars + `…[truncated]`; prefixed with `'` if it starts with `= + - @`, tab or CR (research R11) |

**`error_type` classification** (`validation.classify`, applied in order; first match wins):

| # | Code | Condition | Example detail |
|---|---|---|---|
| 1 | `INVALID_ENCODING` | line contains `�` | `invalid UTF-8 byte(s)` |
| 2 | `MISSING_COLUMNS` | fewer than 5 commas (incl. blank line) | `expected 6 fields, found 4` |
| 3 | `EXTRA_COLUMNS` | more than 5 commas | `expected 6 fields, found 7` |
| 4 | `EMPTY_VALUE` | any of the 6 fields is empty | `clicks is empty` |
| 5 | `INVALID_FORMAT` | a field fails its pattern (including a control character such as `\x1f` or a lone CR inside a field), or the line equals the header | `spend: more than 2 decimals ("1.555")`, `impressions: more than 15 digits`, `impressions: control character`, `header repeated` |
| 6 | `LOGIC_INCONSISTENT` | `clicks > impressions` | `clicks (20) > impressions (10)` |

**Whole line**: `classify` always receives the exact original line (research R2), so commas after a control byte are counted and the code does not depend on where the byte sits.

**Special case**: a blank line that is the **last** line of the file is dropped (not rejected, not counted).

## 5. Run summary

| Field | Type | Notes |
|---|---|---|
| `total_rows` | int | data lines (header and dropped trailing blank line excluded) |
| `valid_rows` | int | Σ `rows` over campaign summaries |
| `rejected_rows` | int | count of rejected rows |
| `rejected_by_code` | dict[code, int] | all 6 codes, zeros included |
| `error_rate` | Fraction | `rejected_rows / total_rows` (0 if `total_rows == 0`) |
| `samples` | list[Rejected row] | first 10 rejected rows in file order |
| `elapsed_seconds` | float | wall time from start to just before exit |
| `peak_memory_bytes` | int | peak private bytes (Windows) / max RSS (Linux, macOS) |
| `exit_code` | 0 / 1 / 2 / 130 | see [contracts/cli.md](./contracts/cli.md) |

## 6. Run lifecycle

```text
START ──► PRECHECK ──fail──► exit 1 (input) / exit 2 (output folder)
            │ ok
            ▼
          PROCESS (one streaming pass: totals + rejected temp file)
            │ engine error ──► cleanup temps ──► exit 2
            ▼
          CLASSIFY rejected temp → rejected_rows.tmp (streamed)
            ▼
          RATE CHECK ──over max──► publish rejected_rows.csv, delete old top10_*.csv ──► exit 1
            │ ok (or no limit)
            ▼
          REPORT: metrics + ranking → top10 temps → publish all 3 (os.replace) ──► exit 0
                  (all rows rejected → header-only top10 files + warning, still exit 0)

Ctrl+C in any state ──► remove temp files ──► exit 130
Any output write failure ──► remove temp files ──► exit 2
```

Invariant: the final names in the output folder only ever hold complete files from a single run (FR-017, clarification Q4).
