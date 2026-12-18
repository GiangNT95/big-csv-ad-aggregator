"""The streaming engine: exact totals, Int128 sums, line numbering of rejected rows."""

import csv
from collections.abc import Callable
from pathlib import Path

import polars as pl

from ad_aggregator import pipeline
from conftest import FIXTURES


def totals_by_id(input_path: Path, tmp_path: Path) -> dict[str, tuple[int, int, int, int, int]]:
    summaries = pipeline.run(input_path, tmp_path / "rejected_raw.csv")
    return {
        s.campaign_id: (s.rows, s.total_impressions, s.total_clicks, s.total_spend_cents, s.total_conversions)
        for s in summaries
    }


def test_readme_example_totals(tmp_path: Path) -> None:
    assert totals_by_id(FIXTURES / "readme_example.csv", tmp_path) == {
        "CMP001": (2, 26000, 640, 9370, 27),
        "CMP002": (2, 16500, 270, 5900, 9),
        "CMP003": (1, 5000, 60, 1500, 3),
    }


def test_spend_is_parsed_to_exact_cents(write_input: Callable[..., Path], tmp_path: Path) -> None:
    path = write_input(
        [
            "A,2025-01-01,9,1,1.5,1",
            "A,2025-01-01,9,1,1.05,1",
            "A,2025-01-01,9,1,7,1",
            "A,2025-01-01,9,1,0.1,1",
        ]
    )
    assert totals_by_id(path, tmp_path)["A"][3] == 150 + 105 + 700 + 10


def test_totals_beyond_int64_are_exact_int128(write_input: Callable[..., Path], tmp_path: Path) -> None:
    big = "999999999999999"
    path = write_input([f"BIG,2025-01-01,{big},{big},{big}.99,{big}"] * 10_000)
    totals = totals_by_id(path, tmp_path)["BIG"]
    assert totals == (
        10_000,
        9_999_999_999_999_990_000,
        9_999_999_999_999_990_000,
        99_999_999_999_999_999 * 10_000,
        9_999_999_999_999_990_000,
    )
    totals_plan, _ = pipeline.build_plans(path, tmp_path / "r.csv", separator="\x1f")
    schema = totals_plan.collect_schema()
    for column in ("impressions", "clicks", "spend_cents", "conversions"):
        assert schema[column] == pl.Int128


def test_conversions_above_clicks_are_accepted(write_input: Callable[..., Path], tmp_path: Path) -> None:
    path = write_input(["VT,2025-01-01,100,5,1.00,9"])
    assert totals_by_id(path, tmp_path) == {"VT": (1, 100, 5, 100, 9)}


def test_clicks_above_impressions_are_rejected(write_input: Callable[..., Path], tmp_path: Path) -> None:
    path = write_input(["OK,2025-01-01,100,5,1.00,1", "BAD,2025-01-01,10,20,1.00,1"])
    assert totals_by_id(path, tmp_path) == {"OK": (1, 100, 5, 100, 1)}


def rejected_lines(input_path: Path, tmp_path: Path) -> list[tuple[int, str]]:
    """(physical line number, exact text) of every line the engine rejected."""
    raw = tmp_path / "rejected_raw.csv"
    pipeline.run(input_path, raw)
    with raw.open(encoding="utf-8", newline="") as handle:
        return [(int(row["row_idx"]) + 2, row["line"]) for row in csv.DictReader(handle)]


VALID = "A,2025-01-01,10,5,1.5,1"


def test_line_numbers_survive_blank_lines_and_odd_bytes(
    write_input: Callable[..., Path], tmp_path: Path
) -> None:
    path = write_input(
        [
            VALID,  # 2
            "",  # 3 blank line in the middle
            b"B,2025-01-01,1\x1f0,5,1.5,1",  # 4 control byte inside a field
            b"C,2025-01-01,10,5,1.5,1\x1f",  # 5 control byte at the end of an otherwise valid row
            b"D,2025-01-01,10,5,1.5,\xff1",  # 6 invalid UTF-8
            b"\rE,2025-01-01,10,5,1.5,1",  # 7 lone CR
            b"F,2025-01-01,10,5,1.5,1\x1f\x1fjunk",  # 8 two control bytes
            VALID,  # 9
        ]
    )
    assert rejected_lines(path, tmp_path) == [
        (3, ""),
        (4, "B,2025-01-01,1\x1f0,5,1.5,1"),
        (5, "C,2025-01-01,10,5,1.5,1\x1f"),
        (6, "D,2025-01-01,10,5,1.5,�1"),
        (7, "\rE,2025-01-01,10,5,1.5,1"),
        (8, "F,2025-01-01,10,5,1.5,1\x1f\x1fjunk"),
    ]
    assert totals_by_id(path, tmp_path) == {"A": (2, 20, 10, 300, 2)}


def test_separator_is_a_byte_absent_from_the_file(write_input: Callable[..., Path]) -> None:
    assert pipeline.choose_separator(write_input([VALID])) == "\x1f"
    assert pipeline.choose_separator(write_input([b"x\x1fy"], name="b.csv")) == "\x1e"
    assert pipeline.choose_separator(write_input([b"x\x1f\x1e\x1d\x1cy"], name="c.csv")) == "\x01"


def test_line_endings_bom_and_missing_final_newline(write_input: Callable[..., Path], tmp_path: Path) -> None:
    lines = [VALID, "A,2025-01-01,10,20,1.5,1", VALID]
    variants = [
        write_input(lines, name="crlf.csv", newline="\r\n"),
        write_input(lines, name="lf.csv", newline="\n"),
        write_input(lines, name="bom.csv", bom=True),
        write_input(lines, name="nofinal.csv", final_newline=False),
        write_input(lines, name="nofinal_lf.csv", newline="\n", final_newline=False),
    ]
    for path in variants:
        assert rejected_lines(path, tmp_path) == [(3, "A,2025-01-01,10,20,1.5,1")], path.name
        assert totals_by_id(path, tmp_path) == {"A": (2, 20, 10, 300, 2)}, path.name
