# tests/test_course_storage.py
"""Every file under assignments/ is stored exactly as the course shipped it (D.279, PI.121).

Normalizing line endings on the way into git would store a CRLF file the course shipped as LF,
and its pinned digest, taken from the shipped bytes, would never match a checkout: cs1090a's CI
refused a pull request on exactly this. .gitattributes unsets text under assignments/, and git
itself is asked: check-attr reports the attribute git will apply to each path.

THE PATHS ARE NAMES, NOT FILES: check-attr needs only the attributes and the names, so three
representative paths are judged in every project, and every file under assignments/ as well.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from gitenv import scrubbed_env

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = (
    "assignments/quiz-99/course-manifest.toml",
    "assignments/quiz-99/notebooks/quiz_99.py",
    "assignments/quiz-99/data/Quiz-99/data/trips.csv",
)


def _text_attributes(repository: Path, paths: list[str]) -> dict[str, str]:
    """git check-attr's own verdict on text for each path: set, unset, auto or unspecified."""
    done = subprocess.run(
        ["git", "check-attr", "-z", "--stdin", "text"],
        cwd=repository,
        input="\0".join(paths).encode() + b"\0",
        capture_output=True,
        check=True,
        env=scrubbed_env(),
    )
    fields = done.stdout.split(b"\0")
    return {fields[i].decode(): fields[i + 2].decode() for i in range(0, len(fields) - 2, 3)}


def test_every_assignment_file_is_stored_as_shipped(tmp_path: Path) -> None:
    """This repository's .gitattributes, judged by git in a scratch repository of its own."""
    present = (
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "assignments").rglob("*")
        if path.is_file() and ".venv" not in path.parts
    )
    paths = sorted({*SAMPLES, *present})
    scratch = tmp_path / "scratch"
    subprocess.run(
        ["git", "init", "-q", str(scratch)], capture_output=True, check=True, env=scrubbed_env()
    )
    shutil.copyfile(ROOT / ".gitattributes", scratch / ".gitattributes")
    attributes = _text_attributes(scratch, paths)
    assert len(attributes) == len(paths), attributes
    converted = {path: value for path, value in attributes.items() if value != "unset"}
    assert converted == {}, converted
