# tests/test_course_vendor.py
"""course:vendor brings an assignment's course archive in by its contents, and pins it (D.279).

Ported from cs1090a-data-science's course:vendor (PI.96), adapted to this hub: data never enters
git (E.6, D.240), so the archive lands under the assignment's ignored data folder, and only the
generated course-manifest.toml, which pins every file by its SHA-256, is committed. The rules are
the upstream's: contents only, re-hashed once copied, never over other bytes, a preview first.

Each proof builds its own archive, shaped like the course's: a Databricks source notebook, a data
file, and the macOS extraction noise that is never course material.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
import tomllib
from pathlib import Path

import pytest

import course_vendor

ASSIGNMENT = "assignment-03"
ARCHIVE = "Assignment-03"
NOTEBOOK = "CSCIE103_2025_Assignment-03.py"
FILES = {
    NOTEBOOK: b"# Databricks notebook source\n# COMMAND ----------\nprint(3)\n",
    "data/trips.csv": b"trip,minutes\n1,12\n",
}
ROOT = Path(__file__).resolve().parent.parent


def _archive(tmp_path: Path, files: dict[str, bytes] = FILES) -> Path:
    archive = tmp_path / "Downloads" / ARCHIVE
    archive.mkdir(parents=True)
    for name, content in files.items():
        (archive / name).parent.mkdir(parents=True, exist_ok=True)
        (archive / name).write_bytes(content)
    (archive / ".DS_Store").write_bytes(b"noise")
    (archive / "__MACOSX").mkdir()
    (archive / "__MACOSX" / "._trips.csv").write_bytes(b"noise")
    return archive


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "assignments" / ASSIGNMENT).mkdir(parents=True)
    return root


def _landed(root: Path) -> Path:
    return root / "assignments" / ASSIGNMENT / "data" / ARCHIVE


def _manifest(root: Path) -> Path:
    return root / "assignments" / ASSIGNMENT / "course-manifest.toml"


def _code(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out)["code"])


def test_course_files_are_copied_by_contents_and_pinned(tmp_path: Path) -> None:
    """Every file arrives byte for byte, noise left behind, and every one is pinned."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    # A MARKED SOURCE MODE the copy must not inherit (D.382). 0o604 is no mode a common umask
    # gives a new file, so the copy differs whether umask is 022, as on a laptop, or 077, as on FAS.
    (archive / NOTEBOOK).chmod(0o604)
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 0
    landed = _landed(root)
    assert {name: (landed / name).read_bytes() for name in FILES} == FILES
    assert not (landed / ".DS_Store").exists()
    assert not (landed / "__MACOSX").exists()
    assert stat.S_IMODE((landed / NOTEBOOK).stat().st_mode) != 0o604
    pinned = course_vendor.read_manifest(_manifest(root))
    expected = {
        f"data/{ARCHIVE}/{name}": hashlib.sha256(content).hexdigest()
        for name, content in FILES.items()
    }
    assert {entry.path: entry.sha256 for entry in pinned.file} == expected


def test_a_preview_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without --yes the plan is judged and reported, and nothing is copied or written."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    assert course_vendor.main([ASSIGNMENT, str(archive)], root=root) == 0
    assert _code(capsys) == "vendor_previewed"
    assert not _landed(root).exists()
    assert not _manifest(root).exists()


def test_a_course_file_with_other_bytes_is_refused(tmp_path: Path) -> None:
    """Never overwritten: a stray edit to course material is what the manifest exists for."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    edited = _landed(root) / NOTEBOOK
    edited.parent.mkdir(parents=True)
    edited.write_bytes(b"# Databricks notebook source\nprint(4)\n")
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 2
    assert edited.read_bytes() == b"# Databricks notebook source\nprint(4)\n"
    assert not _manifest(root).exists()


def test_an_archive_with_no_course_files_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty manifest would be a guard that passes on everything.

    REFUSED FOR BEING EMPTY, NOT ONLY REFUSED: an empty archive also holds no notebook, so the
    exit code alone would pass with this rule gone. The envelope names every reason.
    """
    archive, root = _archive(tmp_path, {}), _repo(tmp_path)
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 2
    assert "no course files found" in str(json.loads(capsys.readouterr().out)["message"])
    assert not _manifest(root).exists()


def test_an_archive_without_a_course_notebook_is_refused(tmp_path: Path) -> None:
    """The course ships each assignment as a Databricks notebook; a folder without one is wrong."""
    files = {name: content for name, content in FILES.items() if name != NOTEBOOK}
    archive, root = _archive(tmp_path, files), _repo(tmp_path)
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 2
    assert not _landed(root).exists()


def test_vendoring_twice_copies_nothing_more(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Identical bytes are already vendored: a second run is a success that writes nothing."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 0
    manifest = _manifest(root).read_bytes()
    capsys.readouterr()
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 0
    assert _code(capsys) == "already_vendored"
    assert _manifest(root).read_bytes() == manifest


def test_a_copy_differing_once_copied_is_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Hashed again once copied: a copy that is not its source undoes every copy of the run."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    real = shutil.copyfile

    def corrupting(source: Path, destination: Path) -> Path:
        copied = Path(real(source, destination))
        if copied.name == "trips.csv":
            copied.write_bytes(b"not the course's bytes")
        return copied

    monkeypatch.setattr(shutil, "copyfile", corrupting)
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 1
    assert _code(capsys) == "vendor_failed"
    assert [path for path in _landed(root).rglob("*") if path.is_file()] == []
    assert not _manifest(root).exists()


def test_a_manifest_with_other_content_is_refused(tmp_path: Path) -> None:
    """A course manifest already here that says something else is never overwritten."""
    archive, root = _archive(tmp_path), _repo(tmp_path)
    _manifest(root).write_text("# written by hand\n", encoding="utf-8")
    assert course_vendor.main([ASSIGNMENT, str(archive), "--yes"], root=root) == 2
    assert _manifest(root).read_text(encoding="utf-8") == "# written by hand\n"
    assert not _landed(root).exists()


def test_every_committed_course_manifest_is_what_course_vendor_writes() -> None:
    """One shape: each committed course-manifest.toml is what its own entries render to.

    THE CONTROL FIRST: a manifest course:vendor writes reads back and renders to itself, so the
    comparison below tells a hand edit from a generated file in any project, even one with no
    assignment vendored yet.
    """
    entry = course_vendor.CourseFile(path="data/A/n.py", size=1, sha256="0" * 64, action="same")
    control = course_vendor.manifest_text("quiz-99", "A", [entry])
    assert course_vendor.rendered(tomllib.loads(control)) == control
    committed = sorted(ROOT.glob("assignments/*/course-manifest.toml"))
    differing = [
        str(path.relative_to(ROOT))
        for path in committed
        if course_vendor.rendered(tomllib.loads(path.read_text(encoding="utf-8")))
        != path.read_text(encoding="utf-8")
    ]
    assert differing == [], differing
