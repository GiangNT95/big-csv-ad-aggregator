"""Shared test helpers: input-file builder, output folder, CLI runner."""

import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
HEADER = "campaign_id,date,impressions,clicks,spend,conversions"


@dataclass(frozen=True)
class CliResult:
    exit_code: int
    stdout: str
    stderr: str


def build_input(
    path: Path,
    lines: Sequence[str | bytes],
    *,
    newline: str = "\r\n",
    bom: bool = False,
    final_newline: bool = True,
    header: str = HEADER,
) -> Path:
    """Write header + lines as raw bytes; str lines are UTF-8 encoded, bytes lines are written as-is."""
    eol = newline.encode()
    parts = [header.encode()] + [line.encode() if isinstance(line, str) else line for line in lines]
    data = eol.join(parts) + (eol if final_newline else b"")
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)
    return path


@pytest.fixture
def write_input(tmp_path: Path) -> Callable[..., Path]:
    def _write(lines: Sequence[str | bytes], name: str = "input.csv", **kwargs: object) -> Path:
        return build_input(tmp_path / name, lines, **kwargs)  # type: ignore[arg-type]

    return _write


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    return tmp_path / "out"


def run_cli(*args: str | Path, timeout: float = 120) -> CliResult:
    proc = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "aggregator.py"), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        cwd=PROJECT_ROOT,
    )
    return CliResult(proc.returncode, proc.stdout, proc.stderr)


@pytest.fixture
def cli() -> Callable[..., CliResult]:
    return run_cli
