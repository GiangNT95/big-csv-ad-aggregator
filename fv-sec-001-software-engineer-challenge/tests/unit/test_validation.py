"""Hand-written classification table (data-model.md §4), independent of both engines."""

import pytest

from ad_aggregator.validation import HEADER, ErrorCode, classify

E = ErrorCode

CASES: list[tuple[str, ErrorCode, str]] = [
    # 1. encoding comes first, whatever else is wrong
    ("CMP�01,2025-01-01,10,5,1.5,1", E.INVALID_ENCODING, "invalid UTF-8"),
    ("CMP�01,2025-01-01", E.INVALID_ENCODING, "invalid UTF-8"),
    # 2. too few fields
    ("", E.MISSING_COLUMNS, "blank line"),
    ("CMP001,2025-01-01,10,5", E.MISSING_COLUMNS, "expected 6 fields, found 4"),
    ("CMP001,2025-01-01,abc,5,1.5", E.MISSING_COLUMNS, "found 5"),  # priority over the bad value
    # 3. too many fields
    ("CMP001,2025-01-01,10,5,1.5,1,", E.EXTRA_COLUMNS, "expected 6 fields, found 7"),
    ("CMP001,2025-01-01,10,5,1.5,1,x,y", E.EXTRA_COLUMNS, "found 8"),
    ("CMP001,2025-01-01,10,5,1.5\x1f,1,", E.EXTRA_COLUMNS, "found 7"),  # commas after a control byte count
    # 4. empty values
    ("CMP001,2025-01-01,10,,1.5,1", E.EMPTY_VALUE, "clicks is empty"),
    (",2025-01-01,10,5,1.5,1", E.EMPTY_VALUE, "campaign_id is empty"),
    ("CMP001,2025-01-01,10,5,1.5,", E.EMPTY_VALUE, "conversions is empty"),
    # 5. format
    (HEADER, E.INVALID_FORMAT, "header repeated"),
    ("CMP001,2025-01-01,abc,5,1.5,1", E.INVALID_FORMAT, 'impressions: not a plain integer ("abc")'),
    ("CMP001,2025-01-01,+5,5,1.5,1", E.INVALID_FORMAT, "impressions: not a plain integer"),
    ("CMP001,2025-01-01,-5,5,1.5,1", E.INVALID_FORMAT, "impressions: not a plain integer"),
    ("CMP001,2025-01-01, 12,5,1.5,1", E.INVALID_FORMAT, "impressions: not a plain integer"),
    ("CMP001,2025-01-01,1e3,5,1.5,1", E.INVALID_FORMAT, 'impressions: not a plain integer ("1e3")'),
    ("CMP001,2025-01-01,10.0,5,1.5,1", E.INVALID_FORMAT, "impressions: not a plain integer"),
    ("CMP001,2025-01-01,١٢,5,1.5,1", E.INVALID_FORMAT, "impressions: not a plain integer"),
    ("CMP001,2025-01-01,1000000000000000,5,1.5,1", E.INVALID_FORMAT, "impressions: more than 15 digits"),
    ("CMP001,2025-01-01,100,5,1.555,1", E.INVALID_FORMAT, 'spend: more than 2 decimals ("1.555")'),
    ("CMP001,2025-01-01,100,5,1000000000000000.5,1", E.INVALID_FORMAT, "spend: more than 15 digits"),
    ("CMP001,2025-01-01,100,5,5.,1", E.INVALID_FORMAT, "spend: not a plain decimal number"),
    ("CMP001,2025-01-01,100,5,$5,1", E.INVALID_FORMAT, "spend: not a plain decimal number"),
    ("CMP001,2025-01-01,100,5,1,1e2", E.INVALID_FORMAT, "conversions: not a plain integer"),
    ("CMP001,2025-1-01,100,5,1.5,1", E.INVALID_FORMAT, "date: expected YYYY-MM-DD"),
    ("CMP001,01/01/2025,100,5,1.5,1", E.INVALID_FORMAT, "date: expected YYYY-MM-DD"),
    ('"CMP001",2025-01-01,100,5,1.5,1', E.INVALID_FORMAT, "campaign_id: only letters, digits"),
    ("CMP 001,2025-01-01,100,5,1.5,1", E.INVALID_FORMAT, "campaign_id: only letters, digits"),
    ("CMP001,2025-01-01,100,5\x1f,1.5,1", E.INVALID_FORMAT, "clicks: control character"),
    ("CMP001,2025-01-01,100,5,1.5,1\x1f", E.INVALID_FORMAT, "conversions: control character"),
    ("\rCMP001,2025-01-01,100,5,1.5,1", E.INVALID_FORMAT, "campaign_id: control character"),
    ("CMP001,2025-01-01,100,5,1.5,1\r", E.INVALID_FORMAT, "conversions: control character"),
    ("CMP001\t,2025-01-01,100,5,1.5,1", E.INVALID_FORMAT, "campaign_id: control character"),
    # 6. logic
    ("CMP001,2025-01-01,10,20,1.00,1", E.LOGIC_INCONSISTENT, "clicks (20) > impressions (10)"),
]


@pytest.mark.parametrize(("line", "code", "detail"), CASES)
def test_classify(line: str, code: ErrorCode, detail: str) -> None:
    result = classify(line)
    assert result is not None, f"{line!r} should be rejected"
    assert result[0] is code
    assert detail in result[1]


@pytest.mark.parametrize(
    "line",
    [
        "CMP001,2025-01-01,12000,300,45.50,12",
        "CMP001,2025-01-01,12000,300,45,12",
        "cmp_a-1,2025-13-45,0,0,0,0",  # dates are checked for format only
        "VT,2025-01-01,100,5,7.00,9",  # conversions > clicks is valid (view-through)
        "BIG,2025-01-01,999999999999999,999999999999999,999999999999999.99,999999999999999",
    ],
)
def test_valid_lines_are_not_classified(line: str) -> None:
    assert classify(line) is None


def test_long_values_are_shortened_in_detail() -> None:
    result = classify(f"CMP001,2025-01-01,{'x' * 500},5,1.5,1")
    assert result is not None
    assert len(result[1]) < 120
