# tests/test_landing_through.py
"""F.253: landing:fetch --through cuts each source file at a data block."""

from __future__ import annotations

from pathlib import Path

from landing_fetch import FetchedFile, cut, cut_all

HEADER = "county,target,data_block_id\n"
ROWS = HEADER + "1,0.5,0\n1,0.7,1\n1,0.9,2\n"


def _fetched(name: str) -> FetchedFile:
    return FetchedFile(name=name, declared_size=0, declared_sha256="", size=None, sha256=None)


def test_a_through_block_lands_only_rows_up_to_it(tmp_path: Path) -> None:
    """Blocks 0 and 1 survive a cut through block 1; block 2 waits for a later landing."""
    path = tmp_path / "train.csv"
    path.write_text(ROWS, encoding="utf-8")
    cut(path, 1)
    assert path.read_text(encoding="utf-8") == HEADER + "1,0.5,0\n1,0.7,1\n"


def test_without_through_the_whole_file_lands(tmp_path: Path) -> None:
    """With no --through, every downloaded file keeps its bytes as the manifest declared them."""
    path = tmp_path / "train.csv"
    path.write_text(ROWS, encoding="utf-8")
    cut_all((_fetched("train.csv"),), tmp_path, None)
    assert path.read_text(encoding="utf-8") == ROWS


def test_a_file_without_a_block_column_lands_whole(tmp_path: Path) -> None:
    """The station-to-county mapping has no data_block_id, so a cut leaves it whole."""
    text = "county,station\n1,a\n2,b\n"
    path = tmp_path / "weather_station_to_county_mapping.csv"
    path.write_text(text, encoding="utf-8")
    cut(path, 0)
    assert path.read_text(encoding="utf-8") == text
