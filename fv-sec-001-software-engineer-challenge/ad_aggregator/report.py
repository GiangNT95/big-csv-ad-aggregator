"""Writing output files: always complete or not at all (FR-017, research R10)."""

import contextlib
import csv
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

from ad_aggregator.errors import OutputError
from ad_aggregator.metrics import REPORT_HEADER, CampaignSummary, format_row
from ad_aggregator.summary import MAX_SAMPLES, RejectedRow
from ad_aggregator.validation import ErrorCode, classify

TOP10_CTR = "top10_ctr.csv"
TOP10_CPA = "top10_cpa.csv"
REJECTED_ROWS = "rejected_rows.csv"
OUTPUT_FILES = (TOP10_CTR, TOP10_CPA, REJECTED_ROWS)
REJECTED_HEADER = ("line_number", "error_type", "detail", "raw_line")
MAX_RAW_LINE = 1000
TRUNCATED_MARK = "…[truncated]"
# Text starting with one of these may be run as a formula when the CSV is opened in a spreadsheet.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def temp_path_for(final_path: Path) -> Path:
    """Hidden temp file next to the final file (same volume, so os.replace is atomic)."""
    return final_path.with_name(f".{final_path.name}.tmp-{os.getpid()}")


@contextlib.contextmanager
def atomic_write(final_path: Path) -> Iterator[TextIO]:
    """Yield a text handle on a temp file; publish it under `final_path` only if the block succeeds."""
    tmp = temp_path_for(final_path)
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            yield handle
        os.replace(tmp, final_path)
    except OSError as exc:
        raise OutputError(f"cannot write {final_path}: {exc.strerror or exc}") from exc
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def write_top10(path: Path, summaries: list[CampaignSummary]) -> None:
    """Write a top-10 report (contracts/output-files.md); an empty list gives a header-only file."""
    with atomic_write(path) as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(REPORT_HEADER)
        writer.writerows(format_row(s) for s in summaries)


def display_text(text: str) -> str:
    """Shorten very long text and neutralise spreadsheet formulas (research R11)."""
    if len(text) > MAX_RAW_LINE:
        text = text[:MAX_RAW_LINE] + TRUNCATED_MARK
    return "'" + text if text.startswith(FORMULA_START) else text


def write_rejected_rows(
    raw_path: Path, out_path: Path, valid_rows: int
) -> tuple[dict[ErrorCode, int], list[RejectedRow]]:
    """Classify the engine's rejected lines and stream them to `rejected_rows.csv`.

    `raw_path` holds (row_idx, line) for every line the engine rejected, in file order. A blank line is
    dropped only when it is the last line of the input, which is known once the whole file is read:
    last row_idx = valid rows + rejected lines - 1.
    Returns the count per reason code and the first MAX_SAMPLES rejected rows.
    """
    counts = dict.fromkeys(ErrorCode, 0)
    samples: list[RejectedRow] = []

    with raw_path.open(encoding="utf-8", newline="") as source, atomic_write(out_path) as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(REJECTED_HEADER)

        def emit(row_idx: int, line: str) -> None:
            problem = classify(line)
            if problem is None:
                raise RuntimeError(f"engine rejected a line the rules accept (line {row_idx + 2})")
            row = RejectedRow(row_idx + 2, problem[0], problem[1], line)
            counts[row.error_type] += 1
            if len(samples) < MAX_SAMPLES:
                samples.append(row)
            writer.writerow([row.line_number, row.error_type, display_text(row.detail), display_text(line)])

        reader = csv.reader(source)
        next(reader, None)  # header
        rejected_lines = 0
        pending_blank: int | None = None  # a blank line is written only once we know it is not the last
        for row_idx_text, line in reader:
            rejected_lines += 1
            if pending_blank is not None:
                emit(pending_blank, "")
                pending_blank = None
            if line == "":
                pending_blank = int(row_idx_text)
            else:
                emit(int(row_idx_text), line)
        if pending_blank is not None and pending_blank != valid_rows + rejected_lines - 1:
            emit(pending_blank, "")

    return counts, samples


def publish(staged: Path, final_path: Path) -> None:
    """Move a fully written staged file to its final name (atomic on the same volume)."""
    try:
        os.replace(staged, final_path)
    except OSError as exc:
        raise OutputError(f"cannot write {final_path}: {exc.strerror or exc}") from exc


def remove_stale_reports(folder: Path) -> None:
    """Delete top-10 reports left by an earlier run, so none sits next to a newer rejected-rows file."""
    for name in (TOP10_CTR, TOP10_CPA):
        try:
            (folder / name).unlink(missing_ok=True)
        except OSError as exc:
            raise OutputError(f"cannot remove old {folder / name}: {exc.strerror or exc}") from exc


def remove_temp_files(folder: Path) -> None:
    """Delete temp files this process left in `folder` (after a failure or Ctrl+C)."""
    for leftover in folder.glob(f".*.tmp-{os.getpid()}"):
        with contextlib.suppress(OSError):
            leftover.unlink()
