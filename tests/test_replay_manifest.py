# tests/test_replay_manifest.py
"""A staging replay's cut files are admitted by their own digests, chained to Git (F.262).

landing:fetch --through cuts a source file, so its bytes are not the bytes the source
manifest records and bronze refused it. landing:fetch now lands a replay manifest naming each
landed file's own digest and, as from_sha256, the digest Git lists for it; bronze admits the
cut only when that digest is the one the source manifest in Git lists.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from landing_fetch import REPLAY, FetchedFile, cut_all, land_replay, replay_manifest
from prosumers_pipeline.bronze.stream import RefusedFileError, check_file, listed_files

ROOT = Path(__file__).resolve().parent.parent
HEADER = ("county", "target", "data_block_id")
ROWS = "county,target,data_block_id\n1,0.5,0\n1,0.7,1\n1,0.9,2\n"
LANDING = "/Volumes/catalog/schema/raw/landing"


@dataclass(frozen=True)
class _Source:
    """The one field check_file reads from a source: its declared header."""

    header: tuple[str, ...]


class _Volume:
    """A raw volume that records each copy and every folder it makes."""

    def __init__(self) -> None:
        self.copies: dict[str, str] = {}
        self.folders: list[str] = []

    def size(self, path: str) -> int | None:
        return len(self.copies[path]) if path in self.copies else None

    def mkdir(self, path: str) -> None:
        self.folders.append(path)

    def copy(self, local: Path, remote: str) -> None:
        self.copies[remote] = local.read_text(encoding="utf-8")


class _Target(BaseModel):
    variables: dict[str, Any] = {}


class _Bundle(BaseModel):
    variables: dict[str, dict[str, Any]]
    targets: dict[str, _Target]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fetched() -> FetchedFile:
    """train.csv as the source manifest declares it: whole, at Git's digest."""
    return FetchedFile(
        name="train.csv",
        declared_size=len(ROWS),
        declared_sha256=_sha(ROWS),
        size=None,
        sha256=None,
    )


def _landed(tmp_path: Path, through: int) -> tuple[Path, list[str]]:
    """train.csv downloaded whole, cut through a block, then both manifests written."""
    downloaded = tmp_path / "train.csv"
    downloaded.write_text(ROWS, encoding="utf-8")
    fetched = _fetched()
    cut_all((fetched,), tmp_path, through)
    source = tmp_path / "source-manifest.toml"
    source.write_text(f'[[files]]\nname = "train.csv"\nsha256 = "{_sha(ROWS)}"\n', encoding="utf-8")
    volume = _Volume()
    land_replay((fetched,), tmp_path, LANDING, volume, through)
    replay = tmp_path / "replay.toml"
    replay.write_text(volume.copies[f"/Volumes/catalog/schema/raw/{REPLAY}"], encoding="utf-8")
    return downloaded, [str(source), str(replay)]


def test_a_cut_the_replay_manifest_names_is_admitted(tmp_path: Path) -> None:
    """The cut through block 1 carries its own digest, and bronze admits it under that one."""
    cut, manifests = _landed(tmp_path, 1)
    listed = listed_files(manifests)
    assert listed["train.csv"] != _sha(ROWS), listed
    stand_in: Any = _Source(HEADER)
    assert check_file(stand_in, cut, listed) == listed["train.csv"]


def test_a_tampered_cut_is_refused(tmp_path: Path) -> None:
    """A row added to the cut after landing changes its digest, so bronze refuses the file."""
    cut, manifests = _landed(tmp_path, 1)
    listed = listed_files(manifests)
    cut.write_text(cut.read_text(encoding="utf-8") + "1,0.9,2\n", encoding="utf-8")
    stand_in: Any = _Source(HEADER)
    with pytest.raises(RefusedFileError, match="the manifest records"):
        check_file(stand_in, cut, listed)


def test_a_cut_of_a_file_the_source_manifest_never_listed_is_refused(tmp_path: Path) -> None:
    """A replay entry cut from a digest Git does not list, or no source at all, adds nothing."""
    _, manifests = _landed(tmp_path, 1)
    other = tmp_path / "source-manifest.toml"
    other.write_text('[[files]]\nname = "train.csv"\nsha256 = "0000"\n', encoding="utf-8")
    with pytest.raises(RefusedFileError, match="which no source manifest lists"):
        listed_files(manifests)
    with pytest.raises(RefusedFileError, match="which no source manifest lists"):
        listed_files(manifests[1:])


def test_landing_through_writes_the_replay_manifest_of_each_cut(tmp_path: Path) -> None:
    """The landed manifest names the cut's digest, Git's digest and the block, every time."""
    downloaded = tmp_path / "train.csv"
    downloaded.write_text(ROWS, encoding="utf-8")
    fetched = _fetched()
    cut_all((fetched,), tmp_path, 1)
    entry = replay_manifest((fetched,), tmp_path, 1).files[0]
    cut = downloaded.read_text(encoding="utf-8")
    assert (entry.sha256, entry.from_sha256, entry.through) == (_sha(cut), _sha(ROWS), 1)
    volume = _Volume()
    destination = f"/Volumes/catalog/schema/raw/{REPLAY}"
    volume.copies[destination] = "x" * 1000
    landed = land_replay((fetched,), tmp_path, LANDING, volume, 1)
    assert [(one.path, one.copied) for one in landed] == [(destination, True)], landed
    assert f'sha256 = "{_sha(cut)}"' in volume.copies[destination]


def test_only_the_staging_target_passes_a_replay_manifest() -> None:
    """Prod reads Git's manifest alone; staging also reads the one landing:fetch lands for it."""
    text = (ROOT / "databricks.yml").read_text(encoding="utf-8")
    bundle = _Bundle.model_validate(yaml.safe_load(text))
    assert bundle.variables["replay_manifest"].get("default") == ""
    passing = {name for name, one in bundle.targets.items() if "replay_manifest" in one.variables}
    assert passing == {"staging"}, passing
    staging = bundle.targets["staging"].variables
    expected = f"/Volumes/{staging['catalog']}/{staging['schema']}/raw/{REPLAY}"
    assert staging["replay_manifest"] == expected, staging["replay_manifest"]
    job = (ROOT / "resources" / "daily_job.yml").read_text(encoding="utf-8")
    assert "contracts/source-manifest.toml,${var.replay_manifest}" in job
