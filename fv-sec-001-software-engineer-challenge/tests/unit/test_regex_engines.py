"""The shared LINE_PATTERN must compile and behave identically in Python `re` and in Polars (research R3)."""

import polars as pl
import pytest

from ad_aggregator.validation import LINE_PATTERN, LINE_RE

CASES: list[tuple[str, bool]] = [
    ("CMP001,2025-01-01,12000,300,45.50,12", True),
    ("CMP001,2025-01-01,12000,300,45.5,12", True),
    ("CMP001,2025-01-01,12000,300,45,12", True),
    ("cmp_a-1,2025-01-01,0,0,0,0", True),
    ("CMP001,2025-01-01,999999999999999,1,0.01,1", True),
    ("CMP001,2025-01-01,1,1,999999999999999.99,1", True),
    ("CMP001,2025-01-01,10,5,1.5,9", True),  # conversions > clicks is allowed by the format
    ("CMP001,2025-01-01,1000000000000000,1,1,1", False),  # 16 digits
    ("CMP001,2025-01-01,12000,300,45.555,12", False),  # 3 decimals
    ("CMP001,2025-01-01,12000,300,.5,12", False),
    ("CMP001,2025-01-01,12000,300,5.,12", False),
    ("CMP001,2025-01-01,1e3,300,45.50,12", False),
    ("CMP001,2025-01-01,+5,3,45.50,12", False),
    ("CMP001,2025-01-01,-5,3,45.50,12", False),
    ("CMP001,2025-01-01, 12,3,45.50,12", False),
    ("CMP001,2025-01-01,12,3,45.50,12 ", False),
    ("CMP001,2025-01-01,12.0,3,45.50,12", False),
    ("CMP001,2025-01-01,١٢,3,45.50,12", False),  # Arabic-Indic digits
    ("CMP001,2025-01-01,٣,3,45.50,12", False),
    ("CMP001,2025-1-01,12,3,45.50,12", False),
    ("CMP001,2025/01/01,12,3,45.50,12", False),
    ("CMP 001,2025-01-01,12,3,45.50,12", False),
    ('"CMP001",2025-01-01,12,3,45.50,12', False),
    ("CMPé,2025-01-01,12,3,45.50,12", False),
    (",2025-01-01,12,3,45.50,12", False),
    ("CMP001,2025-01-01,12,3,45.50", False),
    ("CMP001,2025-01-01,12,3,45.50,12,", False),
    ("CMP001,2025-01-01,12,3,45.50,12\n", False),
    ("CMP001,2025-01-01,12,3,45.50,12\r", False),
    ("\rCMP001,2025-01-01,12,3,45.50,12", False),
    ("campaign_id,date,impressions,clicks,spend,conversions", False),
    ("", False),
]


@pytest.mark.parametrize(("line", "expected"), CASES)
def test_python_engine(line: str, expected: bool) -> None:
    assert (LINE_RE.fullmatch(line) is not None) is expected


def test_polars_engine_agrees_with_python() -> None:
    lines = [line for line, _ in CASES]
    groups = pl.Series(lines).str.extract_groups(LINE_PATTERN)
    polars_ok = groups.struct.field("campaign_id").is_not_null().to_list()
    python_ok = [LINE_RE.fullmatch(line) is not None for line in lines]
    assert polars_ok == python_ok == [expected for _, expected in CASES]


def test_named_groups_are_extracted_the_same() -> None:
    line = "CMP001,2025-01-01,12000,300,45.5,12"
    polars_row = pl.Series([line]).str.extract_groups(LINE_PATTERN).to_list()[0]
    python_row = LINE_RE.fullmatch(line).groupdict()  # type: ignore[union-attr]
    assert (
        polars_row
        == python_row
        == {
            "campaign_id": "CMP001",
            "impressions": "12000",
            "clicks": "300",
            "spend_int": "45",
            "spend_frac": "5",
            "conversions": "12",
        }
    )
