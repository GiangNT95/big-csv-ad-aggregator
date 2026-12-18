"""Exact CTR / CPA, half-up rounding, ranking and formatting (data-model.md §3)."""

from fractions import Fraction

import pytest

from ad_aggregator.metrics import (
    CampaignSummary,
    format_cents,
    format_ratio,
    format_row,
    round_half_up,
    top_cpa,
    top_ctr,
)


def summary(cid: str, imp: int, clk: int, cents: int, conv: int) -> CampaignSummary:
    return CampaignSummary(cid, 1, imp, clk, cents, conv)


@pytest.mark.parametrize(
    ("n", "d", "places", "expected"),
    [
        (1, 8, 2, 13),  # 0.125 -> 0.13 (half-up, banker's rounding would give 0.12)
        (5, 1000, 2, 1),  # 0.005 -> 0.01
        (4, 1000, 2, 0),  # 0.004 -> 0.00
        (1, 20000, 4, 1),  # 0.00005 -> 0.0001
        (1, 20001, 4, 0),  # just below half
        (2, 3, 4, 6667),
        (0, 7, 4, 0),
        (7, 7, 2, 100),
    ],
)
def test_round_half_up(n: int, d: int, places: int, expected: int) -> None:
    assert round_half_up(n, d, places) == expected


def test_format_ratio_and_cents() -> None:
    assert format_ratio(640, 26000, 4) == "0.0246"
    assert format_ratio(9370, 27 * 100, 2) == "3.47"
    assert format_ratio(1, 1, 4) == "1.0000"
    assert format_ratio(3, 10000, 4) == "0.0003"
    assert format_cents(7) == "0.07"
    assert format_cents(12345) == "123.45"
    assert format_cents(0) == "0.00"
    assert format_cents(10**20 + 5) == "1000000000000000000.05"


def test_ctr_and_cpa_are_exact_or_none() -> None:
    s = summary("A", 26000, 640, 9370, 27)
    assert s.ctr == Fraction(640, 26000)
    assert s.cpa == Fraction(9370, 2700)
    assert summary("B", 0, 0, 100, 0).ctr is None
    assert summary("B", 0, 0, 100, 0).cpa is None


def test_format_row_with_empty_cpa() -> None:
    assert format_row(summary("C", 1000, 10, 550, 0)) == ["C", "1000", "10", "5.50", "0", "0.0100", ""]
    assert format_row(summary("D", 26000, 640, 9370, 27)) == [
        "D",
        "26000",
        "640",
        "93.70",
        "27",
        "0.0246",
        "3.47",
    ]


def test_top_ctr_orders_by_exact_value_then_id_and_skips_zero_impressions() -> None:
    rows = [
        summary("B", 100, 10, 0, 0),  # 0.1
        summary("A", 200, 20, 0, 0),  # 0.1 tie -> A before B
        summary("C", 3, 1, 0, 0),  # 0.333...
        summary("Z", 0, 0, 0, 0),  # no impressions -> excluded
        summary("D", 1000000, 100001, 0, 0),  # 0.100001 > 0.1, rounds to the same 0.1000
    ]
    assert [s.campaign_id for s in top_ctr(rows)] == ["C", "D", "A", "B"]


def test_top_cpa_orders_ascending_and_skips_zero_conversions() -> None:
    rows = [
        summary("B", 1, 1, 1000, 1),  # 10.00
        summary("A", 1, 1, 2000, 2),  # 10.00 tie -> A before B
        summary("C", 1, 1, 500, 1),  # 5.00
        summary("Z", 1, 1, 0, 0),  # no conversions -> excluded
    ]
    assert [s.campaign_id for s in top_cpa(rows)] == ["C", "A", "B"]


def test_top_lists_cut_at_ten_and_handle_fewer() -> None:
    many = [summary(f"C{i:02d}", 100, i, 100 * i, i) for i in range(1, 15)]
    assert len(top_ctr(many)) == 10
    assert len(top_cpa(many)) == 10
    assert [s.campaign_id for s in top_ctr(many)][:2] == ["C14", "C13"]
    assert len(top_ctr(many[:3])) == 3
    assert top_cpa([]) == []
