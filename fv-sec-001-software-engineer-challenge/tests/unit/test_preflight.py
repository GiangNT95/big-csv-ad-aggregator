"""Input and output checks that run before any processing (FR-004, contracts/cli.md)."""

from collections.abc import Callable
from pathlib import Path

import pytest

from ad_aggregator.errors import InputError, OutputError
from ad_aggregator.preflight import check_input, check_output
from conftest import FIXTURES


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="input file not found"):
        check_input(tmp_path / "nope.csv")


def test_folder_instead_of_file(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="input path is a folder"):
        check_input(tmp_path)


def test_empty_file() -> None:
    with pytest.raises(InputError, match="input file is empty"):
        check_input(FIXTURES / "empty.csv")


def test_binary_file(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    with pytest.raises(InputError, match="not a text file"):
        check_input(path)


def test_wrong_header() -> None:
    with pytest.raises(InputError, match='wrong header, expected "campaign_id,date,impressions'):
        check_input(FIXTURES / "wrong_header.csv")


def test_header_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "latin1.csv"
    path.write_bytes(b"campa\xefgn_id,date\r\n")
    with pytest.raises(InputError, match="wrong header"):
        check_input(path)


@pytest.mark.parametrize("kwargs", [{}, {"bom": True}, {"newline": "\n"}, {"final_newline": False}])
def test_valid_header_variants(write_input: Callable[..., Path], kwargs: dict[str, object]) -> None:
    check_input(write_input(["CMP1,2025-01-01,1,1,1,1"], **kwargs))


def test_header_only_file_is_accepted(write_input: Callable[..., Path]) -> None:
    check_input(write_input([], final_newline=False))


def test_output_folder_is_created(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b"
    check_output(target, FIXTURES / "readme_example.csv")
    assert target.is_dir()
    assert list(target.iterdir()) == []  # the write probe leaves nothing behind


def test_output_path_is_a_file(tmp_path: Path) -> None:
    existing = tmp_path / "file.txt"
    existing.write_text("x", encoding="utf-8")
    with pytest.raises(OutputError, match="output path is a file"):
        check_output(existing, FIXTURES / "readme_example.csv")


def test_output_folder_under_a_file_cannot_be_created(tmp_path: Path) -> None:
    existing = tmp_path / "file.txt"
    existing.write_text("x", encoding="utf-8")
    with pytest.raises(OutputError, match="cannot create output folder"):
        check_output(existing / "sub", FIXTURES / "readme_example.csv")


def test_input_would_be_overwritten(write_input: Callable[..., Path], tmp_path: Path) -> None:
    path = write_input(["CMP1,2025-01-01,1,1,1,1"], name="top10_ctr.csv")
    with pytest.raises(InputError, match="would be overwritten"):
        check_output(tmp_path, path)
