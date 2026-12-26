# tests/test_worktree_clean.py
"""F.270: worktree:clean removes only the named untracked files, and only with --yes.

Each proof builds a throwaway repository, names it as the worktree, and observes the files on
disk after the command: a dry run changes nothing, --yes removes exactly the named untracked
file, and a tracked, missing, outside or absent path is refused with nothing removed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from worktree_clean import main


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _worktree(tmp_path: Path) -> Path:
    root = tmp_path / "worktree"
    root.mkdir()
    _git(root, "init", "--quiet")
    (root / "kept.txt").write_text("tracked\n", encoding="utf-8")
    _git(root, "add", "kept.txt")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "base")
    (root / "evidence").mkdir()
    (root / "evidence" / "stale.json").write_text("{}\n", encoding="utf-8")
    (root / "evidence" / "other.json").write_text("{}\n", encoding="utf-8")
    return root


def _clean(root: Path, *args: str) -> int:
    return main(["second-run", *args], locate=lambda _: root)


def test_a_dry_run_removes_nothing(tmp_path: Path) -> None:
    """F.270: without --yes the plan is reported and the file stays."""
    root = _worktree(tmp_path)
    assert _clean(root, "evidence/stale.json") == 0
    assert (root / "evidence" / "stale.json").exists()


def test_only_the_named_untracked_file_is_removed_with_yes(tmp_path: Path) -> None:
    """F.270: --yes removes the named file; another untracked file and a tracked one stay."""
    root = _worktree(tmp_path)
    assert _clean(root, "--yes", "evidence/stale.json") == 0
    assert not (root / "evidence" / "stale.json").exists()
    assert (root / "evidence" / "other.json").exists()
    assert (root / "kept.txt").exists()


def test_a_tracked_path_is_refused(tmp_path: Path) -> None:
    """F.270: a tracked path belongs to source:restore, so clean refuses it."""
    root = _worktree(tmp_path)
    assert _clean(root, "--yes", "kept.txt") != 0
    assert (root / "kept.txt").exists()


def test_a_path_that_is_not_an_untracked_file_is_refused(tmp_path: Path) -> None:
    """F.270: a missing path is refused, and the named file beside it is not removed either."""
    root = _worktree(tmp_path)
    assert _clean(root, "--yes", "evidence/stale.json", "evidence/absent.json") != 0
    assert (root / "evidence" / "stale.json").exists()


def test_a_path_outside_the_worktree_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.270: a path that climbs out of the worktree is refused as outside it."""
    root = _worktree(tmp_path)
    (tmp_path / "outside.json").write_text("{}\n", encoding="utf-8")
    assert _clean(root, "--yes", "../outside.json") != 0
    assert "ERR_CLEAN_OUTSIDE" in capsys.readouterr().out
    assert (tmp_path / "outside.json").exists()


def test_naming_no_path_is_refused(tmp_path: Path) -> None:
    """F.270: a clean that names no path has nothing to act on."""
    root = _worktree(tmp_path)
    assert _clean(root, "--yes") != 0
    assert (root / "evidence" / "stale.json").exists()
