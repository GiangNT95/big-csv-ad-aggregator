"""Single source of truth for the export format (data-model.md §2 and §4).

The same LINE_PATTERN is used by the Polars engine (accept / split) and by Python (classification and
the test reference engine), so both always apply identical rules.
"""

import re
from enum import StrEnum

HEADER = "campaign_id,date,impressions,clicks,spend,conversions"
FIELD_NAMES = tuple(HEADER.split(","))
MAX_DIGITS = 15

# `(?P<name>...)` works in both Python `re` and the Rust regex engine used by Polars; `[0-9]` (not `\d`)
# because `\d` also matches non-ASCII digits in both engines.
LINE_PATTERN = (
    r"^(?P<campaign_id>[A-Za-z0-9_-]+),"
    r"[0-9]{4}-[0-9]{2}-[0-9]{2},"
    rf"(?P<impressions>[0-9]{{1,{MAX_DIGITS}}}),"
    rf"(?P<clicks>[0-9]{{1,{MAX_DIGITS}}}),"
    rf"(?P<spend_int>[0-9]{{1,{MAX_DIGITS}}})(?:\.(?P<spend_frac>[0-9]{{1,2}}))?,"
    rf"(?P<conversions>[0-9]{{1,{MAX_DIGITS}}})$"
)
LINE_RE = re.compile(LINE_PATTERN)


class ErrorCode(StrEnum):
    """Reason codes, declared in the order they are checked: a rejected row gets the first that applies."""

    INVALID_ENCODING = "INVALID_ENCODING"
    MISSING_COLUMNS = "MISSING_COLUMNS"
    EXTRA_COLUMNS = "EXTRA_COLUMNS"
    EMPTY_VALUE = "EMPTY_VALUE"
    INVALID_FORMAT = "INVALID_FORMAT"
    LOGIC_INCONSISTENT = "LOGIC_INCONSISTENT"


REPLACEMENT_CHAR = "�"  # what the reader puts in place of bytes that are not valid UTF-8
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_CAMPAIGN_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INTEGER_RE = re.compile(r"[0-9]+")
_DECIMAL_RE = re.compile(r"(?P<int>[0-9]+)(?:\.(?P<frac>[0-9]+))?")
_MAX_SHOWN = 40


def _shown(value: str) -> str:
    """Value quoted for a detail message, control characters escaped, long values shortened."""
    escaped = value.encode("unicode_escape").decode("ascii").replace('"', '\\"')
    if len(escaped) > _MAX_SHOWN:
        escaped = escaped[:_MAX_SHOWN] + "..."
    return f'"{escaped}"'


def _field_problem(name: str, value: str) -> str | None:
    """Why one non-empty field breaks the format, or None if it is fine."""
    if _CONTROL_RE.search(value):
        return f"control character ({_shown(value)})"
    if name == "campaign_id":
        if not _CAMPAIGN_ID_RE.fullmatch(value):
            return f"only letters, digits, '_' and '-' allowed ({_shown(value)})"
    elif name == "date":
        if not _DATE_RE.fullmatch(value):
            return f"expected YYYY-MM-DD ({_shown(value)})"
    elif name == "spend":
        decimal = _DECIMAL_RE.fullmatch(value)
        if decimal is None:
            return f"not a plain decimal number ({_shown(value)})"
        if len(decimal["int"]) > MAX_DIGITS:
            return f"more than {MAX_DIGITS} digits ({_shown(value)})"
        if decimal["frac"] is not None and len(decimal["frac"]) > 2:
            return f"more than 2 decimals ({_shown(value)})"
    else:
        if not _INTEGER_RE.fullmatch(value):
            return f"not a plain integer ({_shown(value)})"
        if len(value) > MAX_DIGITS:
            return f"more than {MAX_DIGITS} digits ({_shown(value)})"
    return None


def classify(line: str) -> tuple[ErrorCode, str] | None:
    """Return (reason code, detail) for a line that must be rejected, or None for a valid line.

    Checks run in ErrorCode order and the first failing check wins (data-model.md §4). `line` is the
    exact original text of one data line, without its line ending.
    """
    if REPLACEMENT_CHAR in line:
        return ErrorCode.INVALID_ENCODING, "invalid UTF-8 byte(s)"
    if line == "":
        return ErrorCode.MISSING_COLUMNS, "blank line"
    fields = line.split(",")
    if len(fields) < len(FIELD_NAMES):
        return ErrorCode.MISSING_COLUMNS, f"expected {len(FIELD_NAMES)} fields, found {len(fields)}"
    if len(fields) > len(FIELD_NAMES):
        return ErrorCode.EXTRA_COLUMNS, f"expected {len(FIELD_NAMES)} fields, found {len(fields)}"
    for name, value in zip(FIELD_NAMES, fields, strict=True):
        if value == "":
            return ErrorCode.EMPTY_VALUE, f"{name} is empty"
    if line == HEADER:
        return ErrorCode.INVALID_FORMAT, "header repeated"
    for name, value in zip(FIELD_NAMES, fields, strict=True):
        problem = _field_problem(name, value)
        if problem is not None:
            return ErrorCode.INVALID_FORMAT, f"{name}: {problem}"
    match = LINE_RE.fullmatch(line)
    if match is None:  # unreachable while the field rules mirror LINE_PATTERN; kept as a safety net
        return ErrorCode.INVALID_FORMAT, "does not match the export format"
    if int(match["clicks"]) > int(match["impressions"]):
        return (
            ErrorCode.LOGIC_INCONSISTENT,
            f"clicks ({match['clicks']}) > impressions ({match['impressions']})",
        )
    return None
