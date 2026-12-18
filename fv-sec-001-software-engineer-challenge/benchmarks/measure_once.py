"""One measured run in a fresh process (used by run_benchmark.py).

    python benchmarks/measure_once.py tool|baseline <csv> <threads> <chunk-size|default> <output-folder>

Prints one JSON line: exit code, in-process seconds, peak private bytes and peak working set.
"""

import json
import os
import sys
import time
from pathlib import Path

mode, csv_path, threads, chunk, output = sys.argv[1:6]
os.environ["POLARS_MAX_THREADS"] = threads
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psutil  # noqa: E402


def peak_memory() -> tuple[int, int]:
    """(peak private bytes, peak working set) on Windows; (max RSS, max RSS) elsewhere."""
    if sys.platform == "win32":
        info = psutil.Process().memory_info()
        return int(info.peak_pagefile), int(info.peak_wset)
    import resource

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return rss, rss


def run_tool() -> int:
    from ad_aggregator.cli import main

    argv = ["--input", csv_path, "--output", output, "--threads", threads]
    if chunk != "default":
        argv += ["--chunk-size", chunk]
    sys.stderr = open(os.devnull, "w")  # noqa: SIM115 - silence progress/summary for clean JSON output
    return main(argv)


def run_baseline() -> int:
    """Plain typed read + group_by with no validation: the lower bound for comparison."""
    import polars as pl

    if chunk != "default":
        pl.Config.set_streaming_chunk_size(int(chunk))
    schema = {
        "campaign_id": pl.String,
        "date": pl.String,
        "impressions": pl.Int64,
        "clicks": pl.Int64,
        "spend": pl.Float64,
        "conversions": pl.Int64,
    }
    (
        pl.scan_csv(csv_path, schema=schema)
        .group_by("campaign_id")
        .agg(pl.len(), pl.col("impressions", "clicks", "spend", "conversions").sum())
        .collect(engine="streaming")
    )
    return 0


started = time.perf_counter()
code = run_tool() if mode == "tool" else run_baseline()
seconds = time.perf_counter() - started
private, working_set = peak_memory()
print(
    json.dumps({"exit": code, "seconds": seconds, "peak_private": private, "peak_working_set": working_set})
)
