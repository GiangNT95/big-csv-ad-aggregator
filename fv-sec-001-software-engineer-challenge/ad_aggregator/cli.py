"""Command-line entry point (contracts/cli.md).

Polars fixes its thread pool when it is first imported, so this module must not import polars (or any
module that does) at module level: the pipeline is imported only after POLARS_MAX_THREADS is set.
"""

import argparse
import os
import signal
import sys
import time
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from typing import NoReturn

from ad_aggregator.errors import AggregatorError, ErrorRateExceeded
from ad_aggregator.metrics import top_cpa, top_ctr
from ad_aggregator.preflight import check_input, check_output
from ad_aggregator.report import (
    REJECTED_ROWS,
    TOP10_CPA,
    TOP10_CTR,
    publish,
    remove_stale_reports,
    remove_temp_files,
    temp_path_for,
    write_rejected_rows,
    write_top10,
)
from ad_aggregator.summary import RunSummary, peak_memory_bytes, print_summary, progress

DEFAULT_MAX_THREADS = 8


class _Parser(argparse.ArgumentParser):
    """argparse exits with code 2 on usage errors; this tool reserves 2 for processing errors."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(1, f"error: {message}\n")


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def _rate(text: str) -> Fraction:
    """Parsed exactly (0.7 means 7/10), so a rate equal to the limit is never 'above' it."""
    try:
        value = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError(f"expected a number between 0 and 1, got {text!r}") from None
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"must be between 0 and 1, got {text}")
    return value


def default_threads() -> int:
    return min(DEFAULT_MAX_THREADS, os.cpu_count() or 1)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = _Parser(
        prog="aggregator.py",
        description="Aggregate an ad-performance CSV export per campaign and write the top 10 campaigns "
        "by CTR and by lowest CPA.",
    )
    parser.add_argument("--input", required=True, help="CSV export to process")
    parser.add_argument("--output", required=True, help="folder for the output files (created if missing)")
    parser.add_argument(
        "--threads",
        type=_positive_int,
        default=default_threads(),
        help="parallel workers (default: %(default)s = min(8, CPU count))",
    )
    parser.add_argument(
        "--chunk-size",
        type=_positive_int,
        default=None,
        help="rows per streaming chunk (default: engine default); never changes results",
    )
    parser.add_argument(
        "--max-error-rate",
        type=_rate,
        default=None,
        help="stop with exit code 1 if rejected rows / data rows is above this rate (0..1)",
    )
    return parser.parse_args(argv)


def _finish(summary: RunSummary, started: float, written: list[Path]) -> None:
    summary.elapsed_seconds = time.perf_counter() - started
    summary.peak_memory_bytes = peak_memory_bytes()
    print_summary(summary, written)


def run(args: argparse.Namespace) -> int:
    """Lifecycle from data-model.md §6: preflight -> process -> classify -> rate check -> publish.

    All output files are first written as temp files in the output folder and only published (renamed)
    at the very end, so a failure or Ctrl+C before that leaves the folder exactly as it was.
    """
    from ad_aggregator import pipeline

    started = time.perf_counter()
    input_path = Path(args.input)
    output_dir = Path(args.output)

    progress(f"checking input: {input_path}")
    check_input(input_path)
    check_output(output_dir, input_path)

    final = {name: output_dir / name for name in (TOP10_CTR, TOP10_CPA, REJECTED_ROWS)}
    staged = {name: temp_path_for(path) for name, path in final.items()}
    summary = RunSummary()
    try:
        progress(f"processing rows ({args.threads} threads)...")
        rejected_raw = temp_path_for(output_dir / "rejected_raw.csv")
        summaries = pipeline.run(input_path, rejected_raw, args.chunk_size)
        summary.valid_rows = sum(s.rows for s in summaries)

        progress(f"writing output files to {output_dir}")
        summary.rejected_by_code, summary.samples = write_rejected_rows(
            rejected_raw, staged[REJECTED_ROWS], summary.valid_rows
        )
        if args.max_error_rate is not None and summary.error_rate > args.max_error_rate:
            publish(staged[REJECTED_ROWS], final[REJECTED_ROWS])
            remove_stale_reports(output_dir)
            _finish(summary, started, [final[REJECTED_ROWS]])
            raise ErrorRateExceeded(
                f"rejected-row rate {float(summary.error_rate):.2%} is above --max-error-rate "
                f"{float(args.max_error_rate):.2%}; see {final[REJECTED_ROWS]}"
            )

        write_top10(staged[TOP10_CTR], top_ctr(summaries))
        write_top10(staged[TOP10_CPA], top_cpa(summaries))
        for name, path in final.items():
            publish(staged[name], path)
    finally:
        remove_temp_files(output_dir)

    if summary.total_rows == 0:
        print("warning: the input has no data rows; top-10 reports contain only the header", file=sys.stderr)
    elif summary.valid_rows == 0:
        print("warning: every data row was rejected; top-10 reports contain only the header", file=sys.stderr)
    _finish(summary, started, list(final.values()))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the process exit code; never lets a traceback reach the user."""
    if hasattr(signal, "SIGBREAK"):  # Windows: treat Ctrl+Break like Ctrl+C (clean stop, exit 130)
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        args = parse_args(argv)
        os.environ["POLARS_MAX_THREADS"] = str(args.threads)
        return run(args)
    except SystemExit as exc:  # --help (0) and usage errors (1) from argparse
        return exc.code if isinstance(exc.code, int) else 1
    except AggregatorError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("interrupted, no output files written", file=sys.stderr)
        return 130
    except Exception as exc:  # last resort: one line instead of a traceback (FR-021)
        print(f"error: unexpected failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
