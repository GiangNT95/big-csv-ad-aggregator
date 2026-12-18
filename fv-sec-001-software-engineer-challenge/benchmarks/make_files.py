"""Build benchmark inputs from the real dataset.

    python benchmarks/make_files.py --source ad_data.csv --out <folder>

Writes ad_1gb.csv (copy), ad_3gb.csv and ad_6gb.csv (header once + the data rows repeated 3x / 6x) and
ad_1gb_dirty.csv (every 100th data row replaced by an invalid row, cycling through every reason code).
About 11 GB in total: delete the folder afterwards.
"""

import argparse
import shutil
from pathlib import Path

CHUNK = 64 * 1024 * 1024
BAD_ROWS = [
    b"CMP001,2025-01-01,10,5",  # MISSING_COLUMNS
    b"CMP001,2025-01-01,10,5,1.5,1,",  # EXTRA_COLUMNS
    b"CMP001,2025-01-01,10,,1.5,1",  # EMPTY_VALUE
    b"CMP001,2025-01-01,1e3,5,1.5,1",  # INVALID_FORMAT
    b"CMP001,2025-01-01,100,5,1.555,1",  # INVALID_FORMAT
    b"CMP001,2025-01-01,10,20,1.00,1",  # LOGIC_INCONSISTENT
    b"CMP\xff01,2025-01-01,10,5,1.5,1",  # INVALID_ENCODING
    b"",  # MISSING_COLUMNS (blank line)
]


def repeat_body(source: Path, target: Path, times: int) -> None:
    with source.open("rb") as src, target.open("wb") as dst:
        header = src.readline()
        dst.write(header)
        body_start = src.tell()
        for _ in range(times):
            src.seek(body_start)
            while chunk := src.read(CHUNK):
                dst.write(chunk)


def make_dirty(source: Path, target: Path, every: int = 100) -> int:
    replaced = 0
    with source.open("rb") as src, target.open("wb") as dst:
        dst.write(src.readline())
        for index, line in enumerate(src, start=1):
            if index % every == 0:
                ending = b"\r\n" if line.endswith(b"\r\n") else b"\n"
                dst.write(BAD_ROWS[replaced % len(BAD_ROWS)] + ending)
                replaced += 1
            else:
                dst.write(line)
    return replaced


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(args.source, args.out / "ad_1gb.csv")
    for times in (3, 6):
        repeat_body(args.source, args.out / f"ad_{times}gb.csv", times)
    replaced = make_dirty(args.source, args.out / "ad_1gb_dirty.csv")
    for path in sorted(args.out.glob("*.csv")):
        print(f"{path.name}: {path.stat().st_size / 1e9:.2f} GB")
    print(f"dirty file: {replaced:,} invalid rows planted")


if __name__ == "__main__":
    main()
