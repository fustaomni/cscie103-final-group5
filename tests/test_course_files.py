# tests/test_course_files.py
"""check:course-files refuses a dropped or hand-edited course manifest, and staged course
files that differ from their pins (D.342).

Ported from cs1090a-data-science's course-files gate, whose rules are kept: judge everything
then report, silence is not a pass, and a hook with no glob. Adapted to D.279: the payload sits
in an ignored folder, so a manifest is judged in every checkout and its files wherever the
archive is staged; an archive not staged here is named, never passed in silence.

Each proof builds its own repository, and writes its manifests with course:vendor's own
manifest_text, so the gate and the vendor cannot disagree about what a manifest looks like.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import check_course_files
import course_vendor
from gitenv import scrubbed_env

ROOT = Path(__file__).resolve().parent.parent
ASSIGNMENT = "assignment-01"
ARCHIVE = "Assignment-01"
FILES = {
    "CSCIE103_2025_Assignment-01.py": b"# Databricks notebook source\nprint(1)\n",
    "data/trips.csv": b"trip,minutes\n1,12\n",
}


def _git(root: Path, *args: str) -> None:
    # NO ADDRESS-SHAPED VALUE: git needs an identity to commit, not a real one.
    identity = ["-c", "user.name=proof", "-c", "user.email=proof"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *args]
    subprocess.run(command, cwd=root, capture_output=True, check=True, env=scrubbed_env())


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    return root


def _vendored(root: Path, assignment: str = ASSIGNMENT) -> Path:
    """An assignment as course:vendor leaves it: its archive staged, its manifest beside it."""
    folder = root / "assignments" / assignment
    entries = []
    for name, content in FILES.items():
        target = folder / "data" / ARCHIVE / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        sha = hashlib.sha256(content).hexdigest()
        path = f"data/{ARCHIVE}/{name}"
        entries.append(
            course_vendor.CourseFile(path=path, size=len(content), sha256=sha, action="same")
        )
    text = course_vendor.manifest_text(assignment, ARCHIVE, entries)
    (folder / course_vendor.MANIFEST).write_text(text, encoding="utf-8")
    return folder


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out))


def test_staged_course_files_matching_their_pins_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every pinned file present with the course's bytes: the commit goes ahead."""
    root = _repo(tmp_path)
    _vendored(root)
    assert check_course_files.main([], root=root) == 0
    assert _outcome(capsys)["code"] == "course_files_intact"


def test_a_staged_file_edited_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stray save to a course file is the failure the pin exists for."""
    root = _repo(tmp_path)
    folder = _vendored(root)
    (folder / "data" / ARCHIVE / "data" / "trips.csv").write_bytes(b"edited\n")
    assert check_course_files.main([], root=root) == 2
    assert "trips.csv differs" in str(_outcome(capsys)["message"])


def test_a_file_dropped_from_a_staged_archive_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Part of an archive staged is an archive with a file gone, never one not staged."""
    root = _repo(tmp_path)
    folder = _vendored(root)
    (folder / "data" / ARCHIVE / "data" / "trips.csv").unlink()
    assert check_course_files.main([], root=root) == 2
    assert "trips.csv is missing" in str(_outcome(capsys)["message"])


def test_an_archive_not_staged_here_is_named_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CI and a fresh worktree hold no payload: said so by name, and the manifest still judged."""
    root = _repo(tmp_path)
    folder = _vendored(root)
    shutil.rmtree(folder / "data")
    assert check_course_files.main([], root=root) == 0
    message = str(_outcome(capsys)["message"])
    assert f"not staged here: assignments/{ASSIGNMENT}/course-manifest.toml" in message


def test_a_hand_edited_manifest_is_refused(tmp_path: Path) -> None:
    """A manifest is course:vendor's output; one that does not render back was edited."""
    root = _repo(tmp_path)
    folder = _vendored(root)
    manifest = folder / course_vendor.MANIFEST
    manifest.write_text(manifest.read_text(encoding="utf-8") + "# a note\n", encoding="utf-8")
    assert check_course_files.main([], root=root) == 2


def test_a_dropped_manifest_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Committed, then gone: a commit cannot take the pins away with it."""
    root = _repo(tmp_path)
    folder = _vendored(root)
    path = f"assignments/{ASSIGNMENT}/{course_vendor.MANIFEST}"
    _git(root, "add", path)
    _git(root, "commit", "-q", "-m", "pin")
    (folder / course_vendor.MANIFEST).unlink()
    assert check_course_files.main([], root=root) == 2
    assert f"{path} is committed but gone" in str(_outcome(capsys)["message"])


def test_every_manifest_is_judged_and_named_in_one_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Judge everything, then report: fixing one never reveals the next on a re-run."""
    root = _repo(tmp_path)
    for assignment in (ASSIGNMENT, "quiz-01"):
        folder = _vendored(root, assignment)
        (folder / "data" / ARCHIVE / "data" / "trips.csv").write_bytes(b"edited\n")
    assert check_course_files.main([], root=root) == 2
    message = str(_outcome(capsys)["message"])
    assert f"assignments/{ASSIGNMENT}/data/{ARCHIVE}/data/trips.csv" in message
    assert f"assignments/quiz-01/data/{ARCHIVE}/data/trips.csv" in message


def test_no_manifest_says_nothing_was_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing pinned is never printed as an OK that implies something was checked."""
    root = _repo(tmp_path)
    assert check_course_files.main([], root=root) == 0
    outcome = _outcome(capsys)
    assert outcome["code"] == "no_course_manifests"
    assert "nothing checked" in str(outcome["message"])


# THE TEMPLATE REPOSITORY'S OWN COURSEWORK (A.3): a generated project carries none of it, and the
# template's README is known by its text, so the project may still write a README of its own.
TEMPLATE_COURSE_FILES = (
    "case-studies",
    "tests/test_case_study_claims.py",
    "context/review-d168.toml",
)
TEMPLATE_README = "Coursework repository: assignments, case studies, and final project."
# The template's course mutation specs are known by their text too (E.15): each mutates the case
# study's proof, so a project step's own e15.toml or e16.toml is never mistaken for them.
TEMPLATE_MUTATION_SPECS = ("contracts/mutations/e15.toml", "contracts/mutations/e16.toml")
TEMPLATE_MUTATION_TEXT = "tests/test_case_study_claims.py"


def _template_course_files(root: Path) -> list[str]:
    """Each template course file under root: by path, or by its text where names collide."""
    present = [path for path in TEMPLATE_COURSE_FILES if (root / path).exists()]
    for path in TEMPLATE_MUTATION_SPECS:
        spec = root / path
        if spec.is_file() and TEMPLATE_MUTATION_TEXT in spec.read_text(encoding="utf-8"):
            present.append(path)
    readme = root / "README.md"
    if readme.is_file() and TEMPLATE_README in readme.read_text(encoding="utf-8"):
        present.append("README.md")
    return present


def test_no_template_course_file_remains() -> None:
    """A.3: none of the template repository's coursework is carried here, and none returns."""
    present = _template_course_files(Path(__file__).resolve().parent.parent)
    assert present == [], present


def test_a_project_mutation_spec_is_not_mistaken_for_the_templates(tmp_path: Path) -> None:
    """E.15: the template's e15.toml is still refused; a project's own e15.toml is not."""
    spec = tmp_path / "contracts" / "mutations" / "e15.toml"
    spec.parent.mkdir(parents=True)
    spec.write_text('test = "tests/test_ml_005_pre.py"\\n', encoding="utf-8")
    assert _template_course_files(tmp_path) == []
    spec.write_text(f'test = "{TEMPLATE_MUTATION_TEXT}"\\n', encoding="utf-8")
    assert _template_course_files(tmp_path) == ["contracts/mutations/e15.toml"]


def test_every_commit_runs_check_course_files_without_a_glob() -> None:
    """No glob, as upstream: the case worth catching is a commit touching something else."""
    hooks = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))
    jobs = hooks["pre-commit"]["jobs"]
    running = [job for job in jobs if job.get("run") == "mise run check:course-files"]
    assert len(running) == 1
    assert "glob" not in running[0]
