"""Polars engine == pure-Python reference engine on generated messy files (FR-023, SC-005)."""

import csv
from collections.abc import Callable
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ad_aggregator import pipeline
from ad_aggregator.report import write_rejected_rows
from ad_aggregator.validation import ErrorCode
from conftest import CliResult, build_input
from reference_engine import reference

DIGITS = st.integers(min_value=0, max_value=10**15 - 1)
IDS = st.sampled_from(["CMP001", "CMP002", "cmp_3", "X-9"])


@st.composite
def valid_row(draw: st.DrawFn) -> str:
    impressions = draw(DIGITS)
    clicks = draw(st.integers(min_value=0, max_value=impressions))
    spend = draw(st.sampled_from(["{}", "{}.{}", "{}.{:02d}"])).format(
        draw(DIGITS), draw(st.integers(0, 9)), draw(st.integers(0, 99))
    )
    return f"{draw(IDS)},2025-01-0{draw(st.integers(1, 9))},{impressions},{clicks},{spend},{draw(DIGITS)}"


@st.composite
def invalid_row(draw: st.DrawFn) -> str | bytes:
    row = draw(valid_row())
    fields = row.split(",")
    kind = draw(st.integers(0, 11))
    if kind == 0:
        return ",".join(fields[: draw(st.integers(1, 5))])
    if kind == 1:
        return row + "," + draw(st.sampled_from(["", "x", "1,2"]))
    if kind == 2:
        fields[draw(st.integers(0, 5))] = ""
        return ",".join(fields)
    if kind == 3:
        bad = ["abc", "+1", "-1", " 1", "1e3", "1.0", "\u0661"]  # last one: Arabic-Indic digit one
        fields[draw(st.integers(2, 5))] = draw(st.sampled_from(bad))
        return ",".join(fields)
    if kind == 4:
        fields[4] = draw(st.sampled_from(["1.555", "5.", ".5", "1,5", "$1"])).replace(",", ".")
        return ",".join(fields)
    if kind == 5:
        fields[draw(st.integers(2, 5))] = "1" * 16
        return ",".join(fields)
    if kind == 6:
        return "LOGIC,2025-01-01,10,11,1.00,1"
    if kind == 7:
        position = draw(st.integers(0, len(row)))
        return (row[:position] + "\x1f" + row[position:]).encode()
    if kind == 8:
        position = draw(st.integers(0, len(row)))
        return row.encode()[:position] + b"\xff" + row.encode()[position:]
    if kind == 9:
        return ""
    if kind == 10:
        return "campaign_id,date,impressions,clicks,spend,conversions"
    return '"' + row + '"'


LINES = st.lists(st.one_of(valid_row(), invalid_row()), min_size=0, max_size=40)


def engine(input_path: Path, work: Path) -> tuple[dict[str, tuple[int, ...]], list[tuple[int, ErrorCode]]]:
    raw = work / "raw.csv"
    summaries = pipeline.run(input_path, raw)
    valid_rows = sum(s.rows for s in summaries)
    write_rejected_rows(raw, work / "rejected_rows.csv", valid_rows)
    with (work / "rejected_rows.csv").open(encoding="utf-8", newline="") as handle:
        rejected = [(int(r["line_number"]), ErrorCode(r["error_type"])) for r in csv.DictReader(handle)]
    totals = {
        s.campaign_id: (s.rows, s.total_impressions, s.total_clicks, s.total_spend_cents, s.total_conversions)
        for s in summaries
    }
    return totals, rejected


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(lines=LINES, newline=st.sampled_from(["\r\n", "\n"]), final_newline=st.booleans())
def test_polars_engine_matches_reference(
    tmp_path: Path, lines: list[str | bytes], newline: str, final_newline: bool
) -> None:
    path = build_input(tmp_path / "input.csv", lines, newline=newline, final_newline=final_newline)
    assert engine(path, tmp_path) == reference(path)


def test_full_cli_matches_reference(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    lines: list[str | bytes] = [
        f"CMP{i % 7:03d},2025-01-01,{1000 + i},{i % 50},{i}.{i % 100:02d},{i % 9}" for i in range(500)
    ]
    lines[10:10] = [
        "CMP001,2025-01-01,1,2,3.00,1",
        "",
        b"CMP\xff,2025-01-01,1,1,1,1",
        "x,y",
        "CMP1,a,1,1,1,1",
    ]
    path = build_input(tmp_path / "input.csv", lines)
    out = tmp_path / "out"
    assert cli("--input", path, "--output", out).exit_code == 0
    expected_totals, expected_rejected = reference(path)
    with (out / "rejected_rows.csv").open(encoding="utf-8", newline="") as handle:
        rejected = [(int(r["line_number"]), ErrorCode(r["error_type"])) for r in csv.DictReader(handle)]
    assert rejected == expected_rejected
    with (out / "top10_ctr.csv").open(encoding="utf-8", newline="") as handle:
        reported = {r["campaign_id"]: int(r["total_impressions"]) for r in csv.DictReader(handle)}
    assert reported == {cid: t[1] for cid, t in expected_totals.items()}
