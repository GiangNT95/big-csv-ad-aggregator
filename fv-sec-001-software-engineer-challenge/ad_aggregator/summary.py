"""Progress lines and the end-of-run summary, all on stderr (FR-018, FR-019, contracts/cli.md)."""

import sys
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import psutil

from ad_aggregator.validation import ErrorCode

MAX_SAMPLES = 10


@dataclass(frozen=True)
class RejectedRow:
    """One rejected input line (data-model.md §4)."""

    line_number: int
    error_type: ErrorCode
    detail: str
    raw_line: str


@dataclass
class RunSummary:
    """Counts and measurements of one run (data-model.md §5)."""

    valid_rows: int = 0
    rejected_by_code: dict[ErrorCode, int] = field(default_factory=lambda: dict.fromkeys(ErrorCode, 0))
    samples: list[RejectedRow] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    peak_memory_bytes: int = 0

    @property
    def rejected_rows(self) -> int:
        return sum(self.rejected_by_code.values())

    @property
    def total_rows(self) -> int:
        return self.valid_rows + self.rejected_rows

    @property
    def error_rate(self) -> Fraction:
        return Fraction(self.rejected_rows, self.total_rows) if self.total_rows else Fraction(0)


def peak_memory_bytes() -> int:
    """Peak private bytes on Windows; peak resident set size elsewhere."""
    if sys.platform == "win32":
        return int(psutil.Process().memory_info().peak_pagefile)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _gigabytes(n_bytes: int) -> str:
    return f"{n_bytes / 1024**3:.1f} GB" if n_bytes >= 1024**3 else f"{n_bytes / 1024**2:.0f} MB"


def format_summary(summary: RunSummary, written: list[Path]) -> str:
    rate = float(summary.error_rate) * 100
    lines = [
        f"Processed {summary.total_rows:,} rows in {summary.elapsed_seconds:.1f} s "
        f"(peak memory {_gigabytes(summary.peak_memory_bytes)})",
        f"  valid:    {summary.valid_rows:,}",
        f"  rejected: {summary.rejected_rows:,} ({rate:.2f}%)",
        "    " + " | ".join(f"{code} {count:,}" for code, count in summary.rejected_by_code.items()),
    ]
    if summary.samples:
        width = max(len(str(s.line_number)) for s in summary.samples)
        lines.append("  samples:")
        lines.extend(
            f"    line {s.line_number:<{width}}  {s.error_type:<18}  {s.detail}" for s in summary.samples
        )
    if written:
        lines.append("Wrote " + ", ".join(str(p) for p in written))
    return "\n".join(lines)


def print_summary(summary: RunSummary, written: list[Path]) -> None:
    print(format_summary(summary, written), file=sys.stderr, flush=True)
