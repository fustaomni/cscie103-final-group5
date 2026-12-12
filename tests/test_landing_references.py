# tests/test_landing_references.py
"""landing:fetch lands the reference files a pipeline module reads, once pinned (F.211).

Prod run 48864902377 failed gold_merge on FileNotFoundError: raw/reference/
county_id_to_name_map.json was never landed, because no manifest declared it. A reference is
declared in contracts/reference-manifest.toml, pinned from the archive's own bytes, and landed
into raw/reference only when runs.landing_fetch finds it present and matching its pin.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from test_landing_fetch import FakeFetch, FakeVolume

from landing_fetch import main

LANDING = "dbfs:/Volumes/c/s/raw/landing"
SOURCE = "https://www.kaggle.com/competitions/predict-energy-behavior-of-prosumers/data"
TRAIN = b"a,b\n1,2\n"
MAP = b'{"0": "HARJUMAA"}'
NAME = "county_id_to_name_map.json"
REFERENCE = f"dbfs:/Volumes/c/s/raw/reference/{NAME}"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _root(tmp_path: Path, pin: str) -> Path:
    root = tmp_path / "checkout"
    (root / "contracts").mkdir(parents=True)
    sources = (
        f'contract = "source-manifest/v1"\nsource = "{SOURCE}"\n\n'
        f'[[files]]\nname = "train.csv"\nsize_bytes = {len(TRAIN)}\nsha256 = "{_sha(TRAIN)}"\n'
    )
    (root / "contracts" / "source-manifest.toml").write_text(sources, encoding="utf-8")
    references = f'contract = "reference-manifest/v1"\n\n[[references]]\nname = "{NAME}"\n{pin}'
    (root / "contracts" / "reference-manifest.toml").write_text(references, encoding="utf-8")
    return root


def _run(tmp_path: Path, pin: str, archive: dict[str, bytes]) -> tuple[int, FakeVolume]:
    volume = FakeVolume()
    code = main(
        ["prod"],
        root=_root(tmp_path, pin),
        resolve=lambda _target: LANDING,
        credentials=lambda: True,
        fetch=FakeFetch(archive),
        volume=volume,
    )
    return code, volume


def _said(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out)["message"])


def _pinned(data: bytes) -> str:
    return f'size_bytes = {len(data)}\nsha256 = "{_sha(data)}"\n'


def test_an_unpinned_reference_is_refused_naming_its_size_and_digest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.211: an unpinned reference lands nothing, and the refusal names the bytes to pin."""
    code, volume = _run(tmp_path, "", {"train.csv": TRAIN, NAME: MAP})
    said = _said(capsys)
    assert code != 0, said
    assert "ERR_LANDING_FETCH_REFERENCE_UNPINNED" in said, said
    assert _sha(MAP) in said and str(len(MAP)) in said, said
    assert volume.copied == [], volume.copied


def test_a_pinned_reference_lands_in_the_reference_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.211: a reference matching its pin lands in raw/reference beside the sources."""
    code, volume = _run(tmp_path, _pinned(MAP), {"train.csv": TRAIN, NAME: MAP})
    said = _said(capsys)
    assert code == 0, said
    assert any(REFERENCE in str(one) for one in volume.copied), volume.copied


def test_a_changed_reference_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """F.211: archive bytes that differ from the pin land nothing."""
    code, volume = _run(tmp_path, _pinned(MAP), {"train.csv": TRAIN, NAME: b'{"0": "OTHER"}'})
    said = _said(capsys)
    assert code != 0, said
    assert "ERR_LANDING_FETCH_REFERENCE_CHANGED" in said, said
    assert volume.copied == [], volume.copied


def test_a_missing_reference_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """F.211: a declared reference the archive lacks lands nothing."""
    code, volume = _run(tmp_path, _pinned(MAP), {"train.csv": TRAIN})
    said = _said(capsys)
    assert code != 0, said
    assert "ERR_LANDING_FETCH_REFERENCE_MISSING" in said, said
    assert volume.copied == [], volume.copied
