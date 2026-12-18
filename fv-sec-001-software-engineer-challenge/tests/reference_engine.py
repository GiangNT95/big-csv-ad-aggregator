"""Pure-Python reference engine (FR-023): standard library only, one line at a time, exact ints.

Deliberately simple and slow; it exists only so the tests can check the Polars engine against an
independent implementation of the same rules.
"""

from pathlib import Path

from ad_aggregator.validation import LINE_RE, ErrorCode, classify

Totals = dict[str, tuple[int, int, int, int, int]]  # rows, impressions, clicks, spend_cents, conversions


def reference(path: Path) -> tuple[Totals, list[tuple[int, ErrorCode]]]:
    raw_lines = path.read_bytes().split(b"\n")
    if raw_lines and raw_lines[-1] == b"":  # text after the final newline is not a line
        raw_lines.pop()
    data_lines = raw_lines[1:]
    if data_lines and data_lines[-1] in (b"", b"\r"):  # a blank last line is ignored
        data_lines.pop()

    totals: Totals = {}
    rejected: list[tuple[int, ErrorCode]] = []
    for line_number, raw in enumerate(data_lines, start=2):
        text = (raw[:-1] if raw.endswith(b"\r") else raw).decode("utf-8", errors="replace")
        problem = classify(text)
        if problem is not None:
            rejected.append((line_number, problem[0]))
            continue
        match = LINE_RE.fullmatch(text)
        assert match is not None
        cents = int(match["spend_int"]) * 100 + int((match["spend_frac"] or "").ljust(2, "0"))
        rows, imp, clk, spend, conv = totals.get(match["campaign_id"], (0, 0, 0, 0, 0))
        totals[match["campaign_id"]] = (
            rows + 1,
            imp + int(match["impressions"]),
            clk + int(match["clicks"]),
            spend + cents,
            conv + int(match["conversions"]),
        )
    return totals, rejected
