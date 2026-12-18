"""Tuning options never change results (SC-007): each setting runs in its own process."""

from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import FIXTURES, CliResult

SETTINGS = [
    ["--chunk-size", "3"],
    ["--chunk-size", "1000"],
    ["--chunk-size", "1000000"],
    ["--threads", "1"],
    ["--threads", "4"],
    ["--threads", "8"],
]


def outputs(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


@pytest.mark.parametrize("fixture", ["mixed_invalid.csv", "readme_example.csv"])
def test_settings_give_identical_bytes(cli: Callable[..., CliResult], tmp_path: Path, fixture: str) -> None:
    baseline = tmp_path / "default"
    assert cli("--input", FIXTURES / fixture, "--output", baseline).exit_code == 0
    expected = outputs(baseline)
    assert set(expected) == {"top10_ctr.csv", "top10_cpa.csv", "rejected_rows.csv"}
    for index, setting in enumerate(SETTINGS):
        folder = tmp_path / f"setting{index}"
        result = cli("--input", FIXTURES / fixture, "--output", folder, *setting)
        assert result.exit_code == 0, result.stderr
        assert outputs(folder) == expected, setting
