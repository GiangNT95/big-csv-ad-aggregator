# Feature Specification: Ad Performance Aggregator

**Feature Branch**: `001-ad-performance-aggregator`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "A command-line tool that reads a large (~1 GB, 26.8M rows) advertising performance CSV export, aggregates it per campaign, and produces the top 10 campaigns by highest CTR and by lowest CPA. Rows that do not match the standard export format are rejected and logged, never fixed. Totals must be exact, memory must stay bounded regardless of file size, failures must be clear with defined exit codes, and the result must be backed by tests and a benchmark."

## Clarifications

### Session 2026-12-17

- Q: Should a row where conversions exceed clicks be rejected as invalid, or accepted as normal data? → A: Accepted (allows view-through conversions); only clicks > impressions is `LOGIC_INCONSISTENT`.
- Q: When the run stops because the rejected-row rate is above the maximum error rate, should the tool still write `rejected_rows.csv`? → A: Yes, write `rejected_rows.csv` only; no top-10 reports; exit code 1.
- Q: How strict should the processing-time target for the 1 GB file be on the reference laptop? → A: Under 5 seconds with default settings.
- Q: If the output folder already holds output files from an earlier run, what should a new run do with them? → A: Each run replaces the tool's own three files; a run stopped by the error rate removes old `top10_*.csv` files so no stale report remains.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Get the top campaign reports from a large export (Priority: P1)

A marketing analyst has a daily advertising export (about 1 GB, tens of millions of rows) and runs one command to get two reports: the 10 campaigns with the highest click-through rate (CTR) and the 10 campaigns with the lowest cost per acquisition (CPA), each showing the campaign's totals.

**Why this priority**: This is the core purpose of the tool and the main deliverable of the challenge. Without it nothing else has value.

**Independent Test**: Run the tool on the 5-row example from the challenge README and on the full dataset; check that both report files exist, have the required columns, and contain the exact expected totals, ratios and order.

**Acceptance Scenarios**:

1. **Given** a valid export file, **When** the user runs the tool with an input file and an output folder, **Then** the output folder contains `top10_ctr.csv` and `top10_cpa.csv`, each with the columns `campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA`.
2. **Given** the README example rows (CMP001–CMP003), **When** the tool runs, **Then** CMP001 shows 26000 impressions, 640 clicks, 93.70 spend, 27 conversions, CTR 0.0246 and CPA 3.47.
3. **Given** campaigns whose total conversions are 0, **When** the CPA report is produced, **Then** those campaigns do not appear in it, and their CPA cell is empty in the CTR report.
4. **Given** two campaigns with exactly the same CTR (or CPA), **When** they are ranked, **Then** the one with the alphabetically smaller campaign ID comes first.
5. **Given** an export with fewer than 10 campaigns, **When** the tool runs, **Then** each report lists all eligible campaigns and no empty rows.
6. **Given** the same input, **When** the tool runs several times with different tuning options, **Then** the output files are byte-for-byte identical.

---

### User Story 2 - Bad rows are rejected and explained, never silently fixed (Priority: P2)

A data engineer wants to trust the numbers. Any row that does not match the standard export format is excluded from the totals and written to the rejected-rows file (`rejected_rows.csv`) with its line number, a reason code, a human-readable detail, and the original line, so the source export can be investigated.

**Why this priority**: Exact, trustworthy totals are the second most important outcome; silently fixing or guessing at broken data would make the top-10 reports unreliable.

**Independent Test**: Run the tool on a small file containing one example of each kind of bad row mixed with valid rows; check that the totals equal the totals of the valid rows only and that each bad row appears in the rejected-rows file with the expected reason code and line number.

**Acceptance Scenarios**:

1. **Given** a row with too few fields, **When** the tool runs, **Then** it is rejected with `MISSING_COLUMNS`.
2. **Given** a row with too many fields (including a trailing comma), **When** the tool runs, **Then** it is rejected with `EXTRA_COLUMNS`.
3. **Given** a row with an empty field, **When** the tool runs, **Then** it is rejected with `EMPTY_VALUE`.
4. **Given** a row with a malformed value (letters, signs, spaces, scientific notation, decimals in a count, more than 2 decimals in spend, more than 15 digits, a date not in `YYYY-MM-DD` form, a repeated header line), **When** the tool runs, **Then** it is rejected with `INVALID_FORMAT` and the detail names the field and the reason.
5. **Given** a row where clicks exceed impressions, **When** the tool runs, **Then** it is rejected with `LOGIC_INCONSISTENT`.
6. **Given** a well-formed row where conversions exceed clicks (view-through conversions), **When** the tool runs, **Then** it is accepted and counted in the totals.
7. **Given** a row containing bytes that are not valid text, **When** the tool runs, **Then** only that row is rejected with `INVALID_ENCODING` and processing continues.
8. **Given** any rejected row, **When** the rejected-rows file is written, **Then** its line number matches the row's physical line in the input file (the header is line 1).
9. **Given** an input with no bad rows, **When** the tool runs, **Then** the rejected-rows file still exists and contains only its header.

---

### User Story 3 - Clear failures and safe interruption (Priority: P3)

Whoever runs the tool (a person or an automated job) gets a clear one-line message and a defined exit code for every failure, never a raw program crash trace, and never finds half-written output files.

**Why this priority**: Required by the challenge ("handle missing files, malformed rows, and edge cases gracefully") and needed for use in automated pipelines.

**Independent Test**: Run the tool with a missing file, a folder instead of a file, an empty file, a wrong header, an unwritable output folder, invalid options, and an interruption; check the message and exit code each time, and that no partial output files remain.

**Acceptance Scenarios**:

1. **Given** a missing input, a folder path, an empty file, a non-text file, or a file whose header is not exactly `campaign_id,date,impressions,clicks,spend,conversions`, **When** the tool runs, **Then** it prints a clear message and exits with code 1.
2. **Given** invalid command-line options, **When** the tool runs, **Then** it prints usage help and exits with code 1.
3. **Given** an output folder that cannot be created or written (or a full disk), **When** the tool runs, **Then** it prints a clear message and exits with code 2.
4. **Given** a maximum error rate option and an input whose rejected-row rate is higher, **When** the tool runs, **Then** it stops with a message stating the rate, writes `rejected_rows.csv` (complete) but not the top-10 reports, removes any `top10_ctr.csv` / `top10_cpa.csv` left by an earlier run, and exits with code 1.
5. **Given** an input in which every data row is invalid, **When** the tool runs without a maximum error rate, **Then** it writes header-only top-10 reports, prints a clear warning, and exits with code 0.
6. **Given** a run in progress, **When** the user interrupts it, **Then** the tool stops with a short message, exits with code 130, and leaves no partial output files.
7. **Given** a successful run, **When** it finishes, **Then** a summary shows total, valid and rejected row counts, the count per reason code, up to 10 sample rejected rows, elapsed time and peak memory.

---

### User Story 4 - Performance evidence and tuning (Priority: P4)

A reviewer wants proof that the tool handles large files efficiently. The tool offers options for the number of parallel workers and the processing chunk size, and the repository contains a benchmark report showing time and peak memory across file sizes and settings.

**Why this priority**: The challenge explicitly asks for processing time and peak memory in the README; tuning options are valuable but the tool must work well with defaults.

**Independent Test**: Run the benchmark on 1, 3 and 6 GB inputs; check that the report lists time and peak memory per setting, the machine specification and software versions, and that memory does not grow with file size.

**Acceptance Scenarios**:

1. **Given** no tuning options, **When** the tool runs, **Then** it uses up to 8 parallel workers, or fewer if the machine has fewer processors.
2. **Given** a worker count or chunk size option, **When** the tool runs, **Then** the output files are identical to a run with defaults.
3. **Given** the benchmark is run, **When** it completes, **Then** the benchmark report and the README show median time and peak memory for each file size and setting, plus a plain-read baseline for comparison.

---

### Edge Cases

- Input with Windows (CRLF) or Unix (LF) line endings, with or without a byte-order mark, with or without a final newline: all produce the same results.
- A single empty line at the very end of the file is ignored, not rejected.
- The header line repeated in the middle of the file (two exports joined): rejected as `INVALID_FORMAT` with detail "header repeated".
- A line containing a control character, such as the unit-separator byte (0x1F) or a lone carriage return: rejected as `INVALID_FORMAT` with detail naming the field and "control character"; commas after the control character still count toward the field count.
- A campaign whose total impressions are 0: CTR is empty and the campaign is excluded from the CTR report.
- A campaign whose total conversions are 0: CPA is empty and the campaign is excluded from the CPA report.
- Totals exceeding what a single row could hold (e.g. 10,000 rows each with 999,999,999,999,999 impressions): totals are still exact.
- Duplicate rows (same campaign and date): both are counted.
- An extremely long malformed line: rejected, and its stored original text is shortened to at most 1,000 characters.
- Rejected original lines containing commas, quotes or text starting with `=`, `+`, `-`, `@`: stored so that opening `rejected_rows.csv` in a spreadsheet shows the text and does not run it as a formula.
- An output folder that does not exist yet: it is created.
- An output folder that already holds `top10_ctr.csv`, `top10_cpa.csv` or `rejected_rows.csv` from an earlier run: a successful run replaces all three; a run stopped by the error rate replaces `rejected_rows.csv` and removes the two old top-10 files. Other files in the folder are never touched.
- An output path that is an existing file (not a folder): exit code 2 with a clear message.
- An input file located inside the output folder with an output file's name (e.g. `results/top10_ctr.csv`): exit code 1 before processing, so the input is never overwritten.

## Requirements *(mandatory)*

### Functional Requirements

**Command-line interface**

- **FR-001**: The tool MUST be runnable as `python aggregator.py --input <csv> --output <folder>`, matching the challenge README.
- **FR-002**: The tool MUST accept optional settings for the number of parallel workers (default: the smaller of 8 and the machine's processor count), the processing chunk size (default chosen by the tool), and a maximum rejected-row rate between 0 and 1 (default: no limit).
- **FR-003**: The tool MUST use these exit codes: 0 success; 1 bad input (including invalid options and exceeding the maximum error rate); 2 processing or output error; 130 interrupted by the user.

**Input checks**

- **FR-004**: Before processing, the tool MUST check that the input exists, is a file, is not empty, is text, and that its first line is exactly `campaign_id,date,impressions,clicks,spend,conversions` after ignoring a byte-order mark and the line ending.
- **FR-005**: The tool MUST read the input without loading the whole file into memory at once.

**Row validation (strict: reject, never fix)**

- **FR-006**: A data row MUST be accepted only if it has exactly 6 fields in this form: campaign ID of letters, digits, `_` or `-`; date as `YYYY-MM-DD` digits; impressions, clicks and conversions as 1–15 plain digits; spend as 1–15 digits optionally followed by a point and 1–2 digits; and clicks ≤ impressions. Conversions MAY exceed clicks (view-through conversions) and MUST NOT cause rejection.
- **FR-007**: Every rejected row MUST receive exactly one reason code, the first that applies in this order: `INVALID_ENCODING`, `MISSING_COLUMNS` (fewer than 6 fields), `EXTRA_COLUMNS` (more than 6 fields), `EMPTY_VALUE`, `INVALID_FORMAT`, `LOGIC_INCONSISTENT` (clicks > impressions).
- **FR-008**: The tool MUST never modify, repair or guess values of a row; a row is either used as-is or rejected.
- **FR-009**: Rejected rows MUST NOT stop processing.
- **FR-010**: All validation rules MUST be defined in one place so every part of the tool and its tests apply the same rules.

**Aggregation and metrics**

- **FR-011**: For each campaign the tool MUST compute total impressions, total clicks, total spend and total conversions over its valid rows, exactly, with no rounding or overflow at any file size.
- **FR-012**: CTR MUST equal total clicks / total impressions (empty when total impressions is 0); CPA MUST equal total spend / total conversions (empty when total conversions is 0). Ratios MUST be computed from the totals, never averaged across rows.
- **FR-013**: The CTR report MUST list the 10 campaigns with the highest CTR, excluding campaigns with empty CTR; the CPA report MUST list the 10 campaigns with the lowest CPA, excluding campaigns with zero conversions.
- **FR-014**: Ranking MUST use exact (unrounded) values; ties MUST be broken by campaign ID in ascending order.

**Outputs**

- **FR-015**: Top-10 reports MUST round half-up: total spend to 2 decimals, CTR to 4 decimals, CPA to 2 decimals; an empty CPA MUST be written as an empty cell.
- **FR-016**: The tool MUST write `rejected_rows.csv` with the columns `line_number,error_type,detail,raw_line`, where `line_number` is the physical line in the input (header = line 1), even when no rows are rejected.
- **FR-017**: Output files MUST appear complete or not at all: an interrupted or failed run MUST NOT leave partial output files, and MUST NOT overwrite the input.
- **FR-018**: Progress (one line as each phase starts: checking input, processing rows, writing output files) and the run summary (FR-019) MUST be written to the error stream, keeping messages separate from data.
- **FR-019**: After a run the tool MUST report total, valid and rejected row counts, the count per reason code, up to 10 sample rejected rows, elapsed time and peak memory.
- **FR-020**: When every data row is rejected, the tool MUST write header-only top-10 reports and print a warning (unless the maximum error rate stops the run first).
- **FR-026**: When the rejected-row rate exceeds the maximum error rate, the tool MUST write the complete `rejected_rows.csv`, MUST NOT write `top10_ctr.csv` or `top10_cpa.csv`, MUST remove those two files if an earlier run left them in the output folder, and MUST exit with code 1. The rate is the number of rejected data rows divided by the number of data rows (header excluded).

**Error handling**

- **FR-021**: The tool MUST never show a raw program crash trace; every failure MUST produce a one-line message and the exit code from FR-003.

**Quality evidence and deliverables**

- **FR-022**: The repository MUST include automated tests covering: each reason code, the README example (exact values), rounding and tie-breaking, exact totals for very large sums, line-ending and encoding variations, every exit code, and identical results across different chunk sizes.
- **FR-023**: The test suite MUST include an independent, simple line-by-line reference calculation and check that it produces the same totals and rejected rows as the tool on randomly generated mixed valid and invalid data.
- **FR-024**: The repository MUST include a benchmark that runs each setting in a fresh process at least 3 times and reports median time and peak memory for 1, 3 and 6 GB inputs, worker counts 4/8/16/22, several chunk sizes, clean vs. about 1% invalid input, and a plain-read baseline, with machine specification and software versions.
- **FR-025**: The repository MUST include the generated `top10_ctr.csv` and `top10_cpa.csv` for the provided dataset, a README (setup, how to run, libraries used, processing time and peak memory for the 1 GB file, design decisions), `PROMPTS.md` with the raw prompts used, a container definition, and pinned dependency versions.

### Key Entities

- **Output files**: the three files the tool writes: the two **top-10 reports** (`top10_ctr.csv`, `top10_cpa.csv`) and the **rejected-rows file** (`rejected_rows.csv`).
- **Ad record**: One line of the export: campaign ID, date, impressions, clicks, spend (USD, up to 2 decimals), conversions. Identified by its line number in the file.
- **Campaign summary**: One per campaign ID: total impressions, total clicks, total spend, total conversions, CTR, CPA, and the number of valid rows.
- **Rejected row**: A record that failed validation: line number, reason code, detail, and the original line text (shortened if very long).
- **Run summary**: Counts of total, valid and rejected rows, count per reason code, sample rejected rows, elapsed time, peak memory, and the exit code.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For the provided 1 GB dataset (26,843,544 rows, 50 campaigns), both top-10 reports match an independent reference calculation exactly, to the last displayed digit.
- **SC-002**: The provided 1 GB dataset is processed in under 5 seconds, from start to exit, on the reference machine (16-core laptop, 32 GB RAM) with default settings.
- **SC-003**: Peak memory stays under 2 GB for inputs of 1, 3 and 6 GB, and grows by less than 25% between the 1 GB and the 6 GB input.
- **SC-004**: Processing time grows roughly in proportion to file size: a 6 GB input takes no more than 7 times as long as a 1 GB input.
- **SC-005**: On a test file seeded with known bad rows, 100% of them are rejected with the expected reason code and line number, and 0 valid rows are rejected.
- **SC-006**: In every tested failure scenario, the user sees a one-line message and the documented exit code, with 0 crash traces and 0 partial output files.
- **SC-007**: All output files are identical across all tested worker counts and chunk sizes.
- **SC-008**: A reviewer can set up and run the tool by following the README alone, in under 10 minutes.

## Assumptions

- The input is a standard machine-generated export: comma-separated, no quoted fields, UTF-8 text. A profile of the provided dataset confirmed this (CRLF line endings, no byte-order mark, no quotes, spend with at most 2 decimals, every row in the strict format).
- Dates are checked for format only (`YYYY-MM-DD` digits), not for calendar validity (e.g. `2025-02-30` is accepted); the date does not affect any output.
- Duplicate rows (same campaign and date) are legitimate and both are counted, since the challenge defines no unique key.
- Numbers longer than 15 digits are treated as malformed; no real advertising count or spend reaches that size.
- Campaign IDs are compared case-sensitively and sorted by plain character order for tie-breaking.
- Rejected original lines are stored shortened to 1,000 characters; the line number allows finding the full line in the input.
- "Peak memory" means the peak private memory of the tool's process as reported by the operating system.
- The reference machine for performance targets is the development laptop: Intel Core Ultra 9 185H (16 cores / 22 threads), 31.5 GB RAM, Windows 11. Earlier exploratory measurements on it: 1.5 s / 1.5 GB for 1 GB, 4.2 s / 1.7 GB for 3 GB, 8.7 s / 1.7 GB for 6 GB.
- Out of scope: date-range filtering, other report types, other input formats, a graphical interface, and repairing bad rows.
