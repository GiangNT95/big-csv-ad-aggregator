"""Argument parsing and the thread setting (research R8)."""

import os
import subprocess
import sys
from fractions import Fraction

import pytest

from ad_aggregator.cli import default_threads, main, parse_args
from conftest import PROJECT_ROOT


def test_default_threads_is_min_of_8_and_cpu_count() -> None:
    assert default_threads() == min(8, os.cpu_count() or 1)
    assert parse_args(["--input", "a", "--output", "b"]).threads == default_threads()


def test_rate_is_parsed_exactly() -> None:
    args = parse_args(["--input", "a", "--output", "b", "--max-error-rate", "0.7"])
    assert args.max_error_rate == Fraction(7, 10)


@pytest.mark.parametrize(
    "extra",
    [
        ["--chunk-size", "0"],
        ["--threads", "-1"],
        ["--threads", "x"],
        ["--max-error-rate", "-0.1"],
        ["--max-error-rate", "abc"],
    ],
)
def test_invalid_values_exit_1(extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--input", "a", "--output", "b", *extra]) == 1
    assert "usage:" in capsys.readouterr().err


def test_help_exits_0() -> None:
    assert main(["--help"]) == 0


def test_threads_are_set_before_polars_is_imported() -> None:
    """In a fresh interpreter: parsing arguments and importing the CLI must not load polars."""
    code = (
        "import sys; from ad_aggregator.cli import parse_args; "
        "parse_args(['--input', 'a', '--output', 'b', '--threads', '3']); "
        "print('polars' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=PROJECT_ROOT, check=True
    )
    assert result.stdout.strip() == "False"


def test_polars_uses_the_requested_thread_count() -> None:
    code = (
        "import os; from ad_aggregator.cli import parse_args; "
        "a = parse_args(['--input', 'a', '--output', 'b', '--threads', '3']); "
        "os.environ['POLARS_MAX_THREADS'] = str(a.threads); "
        "import polars; print(polars.thread_pool_size())"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=PROJECT_ROOT, check=True
    )
    assert result.stdout.strip() == "3"
