"""Atomic publishing of output files and the rejected-rows file format."""

import csv
from pathlib import Path

import pytest

from ad_aggregator.errors import OutputError
from ad_aggregator.report import (
    atomic_write,
    display_text,
    remove_temp_files,
    temp_path_for,
    write_rejected_rows,
)
from ad_aggregator.validation import ErrorCode


def write_raw(path: Path, rows: list[tuple[int, str | None]]) -> Path:
    """Mimic the engine's rejected sink: header + (row_idx, line) with every field quoted."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write('"row_idx","line"\n')
        for idx, line in rows:
            text = "" if line is None else '"' + line.replace('"', '""') + '"'
            handle.write(f'"{idx}",{text}\n')
    return path


def read_rejected(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def test_rejected_rows_quoting_and_codes(tmp_path: Path) -> None:
    raw = write_raw(tmp_path / "raw.csv", [(1, "CMP1,2025-01-01,10,5"), (3, '"CMP1",2025-01-01,1,1,1,1')])
    counts, samples = write_rejected_rows(raw, tmp_path / "rejected_rows.csv", valid_rows=2)
    rows = read_rejected(tmp_path / "rejected_rows.csv")
    assert rows[0] == ["line_number", "error_type", "detail", "raw_line"]
    assert rows[1] == ["3", "MISSING_COLUMNS", "expected 6 fields, found 4", "CMP1,2025-01-01,10,5"]
    assert rows[2][:2] == ["5", "INVALID_FORMAT"]
    assert rows[2][3] == '"CMP1",2025-01-01,1,1,1,1'
    assert counts[ErrorCode.MISSING_COLUMNS] == 1
    assert counts[ErrorCode.INVALID_FORMAT] == 1
    assert [s.line_number for s in samples] == [3, 5]


def test_formula_like_text_is_prefixed() -> None:
    for start in ("=", "+", "-", "@", "\t", "\r"):
        assert display_text(start + "1+1") == "'" + start + "1+1"
    assert display_text("CMP1,2025") == "CMP1,2025"


def test_long_lines_are_truncated() -> None:
    shown = display_text("x" * 5000)
    assert shown == "x" * 1000 + "…[truncated]"


def test_header_only_when_nothing_rejected(tmp_path: Path) -> None:
    raw = write_raw(tmp_path / "raw.csv", [])
    counts, samples = write_rejected_rows(raw, tmp_path / "rejected_rows.csv", valid_rows=5)
    assert read_rejected(tmp_path / "rejected_rows.csv") == [
        ["line_number", "error_type", "detail", "raw_line"]
    ]
    assert sum(counts.values()) == 0
    assert samples == []


def test_only_a_blank_last_line_is_dropped(tmp_path: Path) -> None:
    # data rows: idx 0 valid, idx 1 blank (middle), idx 2 valid, idx 3 blank (last line of the file)
    raw = write_raw(tmp_path / "raw.csv", [(1, None), (3, None)])
    counts, _ = write_rejected_rows(raw, tmp_path / "rejected_rows.csv", valid_rows=2)
    rows = read_rejected(tmp_path / "rejected_rows.csv")
    assert [r[:2] for r in rows[1:]] == [["3", "MISSING_COLUMNS"]]
    assert counts[ErrorCode.MISSING_COLUMNS] == 1


def test_samples_are_capped_at_ten(tmp_path: Path) -> None:
    raw = write_raw(tmp_path / "raw.csv", [(i, "bad") for i in range(25)])
    counts, samples = write_rejected_rows(raw, tmp_path / "rejected_rows.csv", valid_rows=0)
    assert counts[ErrorCode.MISSING_COLUMNS] == 25
    assert len(samples) == 10


def test_success_publishes_file_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    with atomic_write(target) as handle:
        handle.write("a,b\n")
    assert target.read_text(encoding="utf-8") == "a,b\n"
    assert list(tmp_path.iterdir()) == [target]


def test_exception_leaves_no_final_and_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    with pytest.raises(RuntimeError), atomic_write(target) as handle:
        handle.write("partial")
        raise RuntimeError("boom")
    assert list(tmp_path.iterdir()) == []


def test_existing_file_untouched_when_writing_fails(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    target.write_text("old", encoding="utf-8")
    with pytest.raises(KeyboardInterrupt), atomic_write(target) as handle:
        handle.write("new")
        raise KeyboardInterrupt
    assert target.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [target]


def test_os_error_becomes_output_error(tmp_path: Path) -> None:
    target = tmp_path / "missing-folder" / "out.csv"
    with pytest.raises(OutputError, match="cannot write"), atomic_write(target) as handle:
        handle.write("x")


def test_remove_temp_files_only_removes_own_temps(tmp_path: Path) -> None:
    own = temp_path_for(tmp_path / "top10_ctr.csv")
    own.write_text("x", encoding="utf-8")
    other = tmp_path / ".top10_ctr.csv.tmp-999999999"
    other.write_text("x", encoding="utf-8")
    keep = tmp_path / "top10_ctr.csv"
    keep.write_text("x", encoding="utf-8")
    remove_temp_files(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([other.name, keep.name])
