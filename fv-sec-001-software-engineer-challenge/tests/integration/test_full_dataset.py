"""SC-001: on the real ~1 GB dataset the reports equal the independent reference engine.

Opt-in (slow, needs the file):
    AD_DATA_CSV=path/to/ad_data.csv pytest -m slow tests/integration/test_full_dataset.py
"""

import csv
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from ad_aggregator.metrics import CampaignSummary, format_row, top_cpa, top_ctr
from conftest import CliResult
from reference_engine import reference

DATASET = os.environ.get("AD_DATA_CSV")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not DATASET, reason="set AD_DATA_CSV to the dataset path to run"),
]


def read_rows(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))[1:]


def test_reports_match_reference_engine(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    dataset = Path(DATASET or "")
    result = cli("--input", dataset, "--output", tmp_path, timeout=600)
    assert result.exit_code == 0, result.stderr

    totals, rejected = reference(dataset)
    summaries = [CampaignSummary(cid, *values) for cid, values in totals.items()]
    assert read_rows(tmp_path / "top10_ctr.csv") == [format_row(s) for s in top_ctr(summaries)]
    assert read_rows(tmp_path / "top10_cpa.csv") == [format_row(s) for s in top_cpa(summaries)]
    assert [(int(r[0]), r[1]) for r in read_rows(tmp_path / "rejected_rows.csv")] == rejected
