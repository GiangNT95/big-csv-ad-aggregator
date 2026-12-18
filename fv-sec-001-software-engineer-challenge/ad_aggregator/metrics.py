"""Per-campaign metrics, ranking and output formatting with exact integer arithmetic (research R7).

No float is used anywhere: ratios are `Fraction`s, rounding is half-up on integers, so ties and
half-way cases behave identically on every machine.
"""

from dataclasses import dataclass
from fractions import Fraction

TOP_N = 10
REPORT_HEADER = (
    "campaign_id",
    "total_impressions",
    "total_clicks",
    "total_spend",
    "total_conversions",
    "CTR",
    "CPA",
)
CTR_DECIMALS = 4
CPA_DECIMALS = 2


@dataclass(frozen=True)
class CampaignSummary:
    """Totals of one campaign's valid rows (data-model.md §3); spend is in cents."""

    campaign_id: str
    rows: int
    total_impressions: int
    total_clicks: int
    total_spend_cents: int
    total_conversions: int

    @property
    def ctr(self) -> Fraction | None:
        if self.total_impressions == 0:
            return None
        return Fraction(self.total_clicks, self.total_impressions)

    @property
    def cpa(self) -> Fraction | None:
        if self.total_conversions == 0:
            return None
        return Fraction(self.total_spend_cents, self.total_conversions * 100)


def round_half_up(numerator: int, denominator: int, places: int) -> int:
    """numerator / denominator rounded half-up to `places` decimals, as an integer count of 10**-places."""
    scale: int = 10**places
    return (2 * numerator * scale + denominator) // (2 * denominator)


def _fixed(units: int, places: int) -> str:
    digits = str(units).rjust(places + 1, "0")
    return f"{digits[:-places]}.{digits[-places:]}"


def format_ratio(numerator: int, denominator: int, places: int) -> str:
    return _fixed(round_half_up(numerator, denominator, places), places)


def format_cents(cents: int) -> str:
    return _fixed(cents, 2)


def format_row(summary: CampaignSummary) -> list[str]:
    ctr = (
        format_ratio(summary.total_clicks, summary.total_impressions, CTR_DECIMALS)
        if summary.total_impressions
        else ""
    )
    cpa = (
        format_ratio(summary.total_spend_cents, summary.total_conversions * 100, CPA_DECIMALS)
        if summary.total_conversions
        else ""
    )
    return [
        summary.campaign_id,
        str(summary.total_impressions),
        str(summary.total_clicks),
        format_cents(summary.total_spend_cents),
        str(summary.total_conversions),
        ctr,
        cpa,
    ]


def top_ctr(summaries: list[CampaignSummary], n: int = TOP_N) -> list[CampaignSummary]:
    """Highest exact CTR first, ties by campaign_id; campaigns without impressions are excluded."""
    ranked = [(-ctr, s.campaign_id, s) for s in summaries if (ctr := s.ctr) is not None]
    return [s for _, _, s in sorted(ranked, key=lambda item: item[:2])][:n]


def top_cpa(summaries: list[CampaignSummary], n: int = TOP_N) -> list[CampaignSummary]:
    """Lowest exact CPA first, ties by campaign_id; campaigns without conversions are excluded."""
    ranked = [(cpa, s.campaign_id, s) for s in summaries if (cpa := s.cpa) is not None]
    return [s for _, _, s in sorted(ranked, key=lambda item: item[:2])][:n]
