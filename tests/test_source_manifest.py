# tests/test_source_manifest.py
"""Check the Enefit source manifest and Git tracking policy (B.11).

The project records the seven Kaggle source files in contracts/source-manifest.toml.
Each entry gives the filename, size in bytes, data row count, and SHA-256 digest.
Anyone with access to the competition data can compare a downloaded file's digest
with the recorded value before staging it.

The test checks the manifest entries and looks for tracked paths whose basename
matches one of the seven source filenames.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from contract_base import Contract, from_document
from gitenv import git
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "contracts" / "source-manifest.toml"
SOURCES = frozenset(
    {
        "train.csv",
        "client.csv",
        "historical_weather.csv",
        "forecast_weather.csv",
        "electricity_prices.csv",
        "gas_prices.csv",
        "weather_station_to_county_mapping.csv",
    }
)
SHA256 = re.compile(r"[0-9a-f]{64}")


class _File(Contract):
    name: str
    size_bytes: int
    rows: int
    sha256: str


class _Manifest(Contract):
    contract: str
    source: str
    license: str
    volume: str
    files: tuple[_File, ...] = ()


def test_every_staged_file_is_listed_with_its_sha256_and_no_raw_file_is_tracked() -> None:
    """Check that each source is listed once, has positive byte and row counts
    and a distinct SHA-256-formatted digest, and has no matching basename in Git's index.
    """
    assert MANIFEST.is_file(), MANIFEST
    document = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    files = nonempty(from_document(_Manifest, document).files)
    names = sorted(one.name for one in files)
    assert names == sorted(SOURCES), names
    unproven = [
        one.name
        for one in files
        if not SHA256.fullmatch(one.sha256) or one.size_bytes <= 0 or one.rows <= 0
    ]
    assert unproven == [], unproven
    assert len({one.sha256 for one in files}) == len(files), "two files share one digest"
    listing = git("ls-files", cwd=ROOT)
    assert listing.returncode == 0, listing.stderr
    tracked = nonempty(line for line in listing.stdout.splitlines() if line)
    committed = [path for path in tracked if Path(path).name in SOURCES]
    assert committed == [], committed
