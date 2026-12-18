"""End-to-end CLI behaviour (contracts/cli.md, contracts/output-files.md)."""

import csv
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from ad_aggregator import cli as cli_module
from ad_aggregator import pipeline
from conftest import FIXTURES, PROJECT_ROOT, CliResult, build_input

OUTPUT_FILES = {"top10_ctr.csv", "top10_cpa.csv", "rejected_rows.csv"}

README_CTR = (
    "campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA\n"
    "CMP001,26000,640,93.70,27,0.0246,3.47\n"
    "CMP002,16500,270,59.00,9,0.0164,6.56\n"
    "CMP003,5000,60,15.00,3,0.0120,5.00\n"
)
README_CPA = (
    "campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA\n"
    "CMP001,26000,640,93.70,27,0.0246,3.47\n"
    "CMP003,5000,60,15.00,3,0.0120,5.00\n"
    "CMP002,16500,270,59.00,9,0.0164,6.56\n"
)


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def test_readme_example_reports_match_contract(cli: Callable[..., CliResult], out_dir: Path) -> None:
    result = cli("--input", FIXTURES / "readme_example.csv", "--output", out_dir)
    assert result.exit_code == 0, result.stderr
    assert read(out_dir / "top10_ctr.csv") == README_CTR
    assert read(out_dir / "top10_cpa.csv") == README_CPA
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


def test_repeated_runs_give_identical_bytes(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    outputs = []
    for name in ("run1", "run2"):
        assert cli("--input", FIXTURES / "readme_example.csv", "--output", tmp_path / name).exit_code == 0
        outputs.append({p.name: p.read_bytes() for p in (tmp_path / name).iterdir()})
    assert outputs[0] == outputs[1]


def test_summary_and_progress_on_stderr(cli: Callable[..., CliResult], out_dir: Path) -> None:
    result = cli("--input", FIXTURES / "readme_example.csv", "--output", out_dir)
    assert "checking input" in result.stderr
    assert "processing rows" in result.stderr
    assert "writing output files" in result.stderr
    assert "Processed 5 rows" in result.stderr
    assert "peak memory" in result.stderr


def test_mixed_invalid_matches_expected_rejections(cli: Callable[..., CliResult], out_dir: Path) -> None:
    assert cli("--input", FIXTURES / "mixed_invalid.csv", "--output", out_dir).exit_code == 0
    with (out_dir / "rejected_rows.csv").open(encoding="utf-8", newline="") as handle:
        got = [(r["line_number"], r["error_type"]) for r in csv.DictReader(handle)]
    with (FIXTURES / "mixed_invalid.expected.csv").open(encoding="utf-8", newline="") as handle:
        expected = [(r["line_number"], r["error_type"]) for r in csv.DictReader(handle)]
    assert got == expected


def files_in(folder: Path) -> set[str]:
    return {p.name for p in folder.iterdir()} if folder.exists() else set()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--input", "missing.csv"], "error: input file not found"),
        (["--input", str(FIXTURES)], "error: input path is a folder"),
        (["--input", str(FIXTURES / "empty.csv")], "error: input file is empty"),
        (["--input", str(FIXTURES / "wrong_header.csv")], "error: wrong header"),
    ],
)
def test_bad_input_exits_1(
    cli: Callable[..., CliResult], out_dir: Path, args: list[str], message: str
) -> None:
    result = cli(*args, "--output", out_dir)
    assert result.exit_code == 1
    assert message in result.stderr
    assert "Traceback" not in result.stderr
    assert files_in(out_dir) == set()


@pytest.mark.parametrize(
    "extra", [["--threads", "0"], ["--max-error-rate", "1.5"], ["--chunk-size", "0"], ["--bogus"]]
)
def test_bad_options_exit_1(cli: Callable[..., CliResult], out_dir: Path, extra: list[str]) -> None:
    result = cli("--input", FIXTURES / "readme_example.csv", "--output", out_dir, *extra)
    assert result.exit_code == 1
    assert "usage:" in result.stderr
    assert files_in(out_dir) == set()


def test_output_path_is_a_file_exits_2(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    existing = tmp_path / "file.txt"
    existing.write_text("x", encoding="utf-8")
    result = cli("--input", FIXTURES / "readme_example.csv", "--output", existing)
    assert result.exit_code == 2
    assert "error: output path is a file" in result.stderr
    assert existing.read_text(encoding="utf-8") == "x"


def test_unwritable_output_exits_2(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    blocker = tmp_path / "file.txt"
    blocker.write_text("x", encoding="utf-8")
    result = cli("--input", FIXTURES / "readme_example.csv", "--output", blocker / "sub")
    assert result.exit_code == 2
    assert "error: cannot create output folder" in result.stderr


def test_input_inside_output_with_report_name_exits_1(cli: Callable[..., CliResult], tmp_path: Path) -> None:
    victim = build_input(tmp_path / "top10_ctr.csv", ["CMP1,2025-01-01,1,1,1,1"])
    before = victim.read_bytes()
    result = cli("--input", victim, "--output", tmp_path)
    assert result.exit_code == 1
    assert "would be overwritten" in result.stderr
    assert victim.read_bytes() == before


def test_all_rows_invalid_writes_header_only_reports(cli: Callable[..., CliResult], out_dir: Path) -> None:
    result = cli("--input", FIXTURES / "all_invalid.csv", "--output", out_dir)
    assert result.exit_code == 0
    assert "warning: every data row was rejected" in result.stderr
    header = "campaign_id,total_impressions,total_clicks,total_spend,total_conversions,CTR,CPA\n"
    assert read(out_dir / "top10_ctr.csv") == header
    assert read(out_dir / "top10_cpa.csv") == header
    assert len(read(out_dir / "rejected_rows.csv").splitlines()) == 4


def test_error_rate_above_limit_keeps_only_rejected_rows(
    cli: Callable[..., CliResult], out_dir: Path
) -> None:
    out_dir.mkdir()
    for name in ("top10_ctr.csv", "top10_cpa.csv"):
        (out_dir / name).write_text("stale", encoding="utf-8")
    result = cli("--input", FIXTURES / "mostly_invalid.csv", "--output", out_dir, "--max-error-rate", "0.5")
    assert result.exit_code == 1
    assert "rejected-row rate 70.00% is above --max-error-rate 50.00%" in result.stderr
    assert files_in(out_dir) == {"rejected_rows.csv"}
    assert len(read(out_dir / "rejected_rows.csv").splitlines()) == 8


def test_error_rate_at_or_below_limit_succeeds(cli: Callable[..., CliResult], out_dir: Path) -> None:
    result = cli("--input", FIXTURES / "mostly_invalid.csv", "--output", out_dir, "--max-error-rate", "0.7")
    assert result.exit_code == 0
    assert files_in(out_dir) == OUTPUT_FILES


def test_interrupt_in_process_exits_130_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], out_dir: Path
) -> None:
    def interrupted_run(input_path: Path, rejected_path: Path, chunk_size: int | None = None) -> None:
        rejected_path.write_text("partial", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "run", interrupted_run)
    code = cli_module.main(["--input", str(FIXTURES / "readme_example.csv"), "--output", str(out_dir)])
    assert code == 130
    assert "interrupted, no output files written" in capsys.readouterr().err
    assert files_in(out_dir) == set()


@pytest.mark.slow
def test_ctrl_c_on_a_real_run_exits_130_without_files(tmp_path: Path) -> None:
    row = b"CMP001,2025-01-01,12000,300,45.50,12\r\n"
    big = tmp_path / "big.csv"
    with big.open("wb") as handle:
        handle.write(b"campaign_id,date,impressions,clicks,spend,conversions\r\n")
        handle.write(row * 8_000_000)  # ~300 MB
    out = tmp_path / "out"
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        [sys.executable, str(PROJECT_ROOT / "aggregator.py"), "--input", str(big), "--output", str(out)],
        stderr=subprocess.PIPE,
        text=True,
        creationflags=flags,
    )
    time.sleep(1.0)
    os.kill(proc.pid, signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
    _, stderr = proc.communicate(timeout=60)
    assert proc.returncode == 130, stderr
    assert "interrupted" in stderr
    assert not (files_in(out) & OUTPUT_FILES)
    assert not [name for name in files_in(out) if ".tmp-" in name]
