"""Checks that run before any processing, so bad input or output fails fast with exit 1 or 2 (FR-004)."""

import contextlib
from pathlib import Path

from ad_aggregator.errors import InputError, OutputError
from ad_aggregator.report import OUTPUT_FILES, temp_path_for
from ad_aggregator.validation import HEADER

SNIFF_BYTES = 64 * 1024
UTF8_BOM = b"\xef\xbb\xbf"
_MAX_SHOWN_HEADER = 80


def check_input(path: Path) -> None:
    """The input must be an existing, non-empty text file whose first line is exactly HEADER."""
    if not path.exists():
        raise InputError(f"input file not found ({path})")
    if path.is_dir():
        raise InputError(f"input path is a folder, expected a file ({path})")
    try:
        if path.stat().st_size == 0:
            raise InputError(f"input file is empty ({path})")
        with path.open("rb") as handle:
            head = handle.read(SNIFF_BYTES)
    except OSError as exc:
        raise InputError(f"cannot read input file ({path}): {exc.strerror or exc}") from exc

    if b"\x00" in head:
        raise InputError(f"input is not a text file, binary data found ({path})")
    first_line = head.split(b"\n", 1)[0].removeprefix(UTF8_BOM).removesuffix(b"\r")
    header = first_line.decode("utf-8", errors="replace")
    if header != HEADER:
        shown = header if len(header) <= _MAX_SHOWN_HEADER else header[:_MAX_SHOWN_HEADER] + "..."
        raise InputError(f'wrong header, expected "{HEADER}" (got "{shown}")')


def check_output(folder: Path, input_path: Path) -> None:
    """The output folder must exist (created if missing), be writable, and not hold the input file."""
    if folder.exists() and not folder.is_dir():
        raise OutputError(f"output path is a file, expected a folder ({folder})")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputError(f"cannot create output folder ({folder}): {exc.strerror or exc}") from exc

    resolved_input = input_path.resolve()
    if any((folder / name).resolve() == resolved_input for name in OUTPUT_FILES):
        raise InputError(f"input file would be overwritten by an output file ({input_path})")

    probe = temp_path_for(folder / "write-probe")
    try:
        probe.write_bytes(b"")
    except OSError as exc:
        raise OutputError(f"cannot write to output folder ({folder}): {exc.strerror or exc}") from exc
    finally:
        with contextlib.suppress(OSError):
            probe.unlink(missing_ok=True)
