# tests/test_source_search_binary.py
"""F.261: source:search skips a file it cannot read as UTF-8 text and names it.

A Latin-1 file holds no NUL byte, so git grep's -I does not judge it binary and prints its line;
before F.261 that line failed to decode and the whole search stopped with no match reported.
"""

from __future__ import annotations

from pathlib import Path

from gitenv import git
from source_search import NOT_UTF8, Skipped, search


def _repository(tmp_path: Path) -> Path:
    """A repository holding one UTF-8 file and one Latin-1 file, both with a matching line."""
    made = git("init", "--quiet", cwd=tmp_path)
    assert made.returncode == 0, made.stderr
    (tmp_path / "text.txt").write_text("a match in UTF-8 text\n", encoding="utf-8")
    (tmp_path / "latin.txt").write_bytes("caf\u00e9 match\n".encode("latin-1"))
    return tmp_path


def test_a_file_that_is_not_utf8_is_skipped_and_named(tmp_path: Path) -> None:
    found = search(_repository(tmp_path), "match", ["."], untracked=True)

    assert [match.path for match in found.matches] == ["text.txt"], found
    assert found.skipped == (Skipped(path="latin.txt", reason=NOT_UTF8),), found


def test_git_keeps_a_byte_that_is_not_utf8_when_asked(tmp_path: Path) -> None:
    repository = _repository(tmp_path)

    kept = git(
        "grep",
        "--untracked",
        "-e",
        "match",
        "--",
        "latin.txt",
        cwd=repository,
        errors="surrogateescape",
    )

    assert kept.returncode == 0, kept.stderr
    assert "\udce9" in kept.stdout, kept.stdout
