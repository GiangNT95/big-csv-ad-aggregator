"""One streaming pass over the input (research R1-R5).

Each physical line is read as one raw string, validated and split by the shared LINE_PATTERN, and
routed to one of two outputs executed together by a single `collect_all`:
  - valid rows   -> per-campaign Int128 totals (tiny, in memory)
  - rejected rows -> streamed to a CSV file by `sink_csv`, never held in memory

This is the only module that imports polars: the CLI imports it after setting POLARS_MAX_THREADS.
"""

import mmap
from pathlib import Path

import polars as pl

from ad_aggregator.errors import InputError
from ad_aggregator.metrics import CampaignSummary
from ad_aggregator.validation import LINE_PATTERN

TOTAL_COLUMNS = ("impressions", "clicks", "spend_cents", "conversions")
REJECTED_COLUMNS = ("row_idx", "line")

# Single ASCII bytes that never appear in a valid row. The first one absent from the whole file is used
# as the CSV "separator", so every line lands whole in one column, byte for byte.
SEPARATOR_CANDIDATES = (
    "\x1f\x1e\x1d\x1c"
    + "".join(map(chr, range(0x01, 0x09)))
    + "\x0b\x0c"
    + "".join(map(chr, range(0x0E, 0x1C)))
    + "\x7f\x00"
)


def choose_separator(input_path: Path) -> str:
    """Return a byte that does not occur anywhere in the file (normally found in one fast scan)."""
    if input_path.stat().st_size == 0:  # mmap cannot map an empty file
        return SEPARATOR_CANDIDATES[0]
    with input_path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for candidate in SEPARATOR_CANDIDATES:
            if data.find(candidate.encode()) == -1:
                return candidate
    raise InputError(f"input contains every control character, it is not a CSV export ({input_path})")


def _read_lines(input_path: Path, separator: str) -> pl.LazyFrame:
    """One row per line after the header: `row_idx` (line number - 2) and raw `line` (null if blank)."""
    return pl.scan_csv(
        input_path,
        has_header=False,
        skip_rows=1,
        separator=separator,
        quote_char=None,
        schema={"line": pl.String},
        encoding="utf8-lossy",
        row_index_name="row_idx",
    )


def build_plans(input_path: Path, rejected_path: Path, separator: str) -> tuple[pl.LazyFrame, pl.LazyFrame]:
    """Return (totals plan, rejected-rows sink plan) sharing one scan of the input."""
    fields = pl.col("line").str.extract_groups(LINE_PATTERN)
    parsed = _read_lines(input_path, separator).with_columns(
        fields.struct.field("campaign_id"),
        fields.struct.field("impressions").cast(pl.Int64),
        fields.struct.field("clicks").cast(pl.Int64),
        fields.struct.field("conversions").cast(pl.Int64),
        (
            fields.struct.field("spend_int").cast(pl.Int64) * 100
            + fields.struct.field("spend_frac").fill_null("").str.pad_end(2, "0").cast(pl.Int64)
        ).alias("spend_cents"),
    )
    accepted = (pl.col("campaign_id").is_not_null() & (pl.col("clicks") <= pl.col("impressions"))).fill_null(
        False
    )
    flagged = parsed.with_columns(accepted.alias("accepted"))

    totals = (
        flagged.filter(pl.col("accepted"))
        .group_by("campaign_id")
        .agg(pl.len().alias("rows"), pl.col(TOTAL_COLUMNS).cast(pl.Int128).sum())
    )
    rejected = flagged.filter(~pl.col("accepted")).select(REJECTED_COLUMNS)
    # Every field quoted so a lone CR inside a rejected line survives the round trip through CSV.
    sink = rejected.sink_csv(rejected_path, lazy=True, maintain_order=True, quote_style="always")
    return totals, sink


def run(input_path: Path, rejected_path: Path, chunk_size: int | None = None) -> list[CampaignSummary]:
    """Process the whole file once; rejected rows are written to `rejected_path` (row_idx, line)."""
    if chunk_size is not None:
        pl.Config.set_streaming_chunk_size(chunk_size)
    totals_plan, sink_plan = build_plans(input_path, rejected_path, choose_separator(input_path))
    totals, _ = pl.collect_all([totals_plan, sink_plan], engine="streaming")
    return [
        CampaignSummary(
            campaign_id=row["campaign_id"],
            rows=row["rows"],
            total_impressions=row["impressions"],
            total_clicks=row["clicks"],
            total_spend_cents=row["spend_cents"],
            total_conversions=row["conversions"],
        )
        for row in totals.sort("campaign_id").iter_rows(named=True)
    ]
