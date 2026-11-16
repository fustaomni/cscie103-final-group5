# tests/test_rebase_abandon.py
"""rebase:abandon leaves a rebase stopped before D.298, moving nothing it does not own (D.475).

A refresh merges and never rebases (D.298), so no new rebase stops, yet worktrees still hold
rebases that stopped before it. git rebase --abort, the one rebase D.297 permits, puts HEAD
back on the branch the rebase began from. That is proven here on a real stopped rebase: the
branch keeps its tip and every commit its reflog names, and a merge or nothing in progress
is refused untouched.
"""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from merge_state import conflicts


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=check,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repo(tmp_path: Path) -> Path:
    """One commit on main, then a feature branch; a repo-local identity, never a guessed one."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "merge.conflictStyle", "merge")
    _git(tmp_path, "config", "user.useConfigOnly", "true")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    (tmp_path / "f.txt").write_text("line1\nshared\nline3\n", encoding="utf-8")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    return tmp_path


def _diverged(tmp_path: Path) -> Path:
    """main and feature change the same line, and feature is checked out."""
    repo = _repo(tmp_path)
    (repo / "f.txt").write_text("line1\nfeature\nline3\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "feature change")
    _git(repo, "switch", "-q", "main")
    (repo / "f.txt").write_text("line1\nmain\nline3\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "main change")
    _git(repo, "switch", "-q", "feature")
    return repo


def _stopped(tmp_path: Path) -> Path:
    """feature is rebased onto main and stops on the conflict, as a refresh did before D.298."""
    repo = _diverged(tmp_path)
    _git(repo, "rebase", "main", check=False)
    return repo


def _branch(repo: Path) -> tuple[str, frozenset[str]]:
    """feature's commit and every commit its reflog names."""
    tip = _git(repo, "rev-parse", "refs/heads/feature")
    named = _git(repo, "reflog", "show", "--format=%H", "refs/heads/feature").split()
    return tip, frozenset(named)


def _subject() -> ModuleType:
    module = importlib.import_module("merge_state")
    assert hasattr(module, "abandon_rebase"), "merge_state has no abandon_rebase"
    return module


def test_a_stopped_rebase_is_abandoned_to_the_branch_it_began_from(tmp_path: Path) -> None:
    """D.475: the rebase is gone, HEAD is back on feature at its own tip, the tree clean."""
    repo = _stopped(tmp_path)
    assert conflicts(repo).operation == "rebase"
    tip, _ = _branch(repo)
    result = _subject().abandon_rebase(repo)
    assert result.outcome == "aborted", result.message
    assert conflicts(repo).operation == "none"
    assert _git(repo, "symbolic-ref", "HEAD") == "refs/heads/feature"
    assert _git(repo, "rev-parse", "HEAD") == tip
    assert _git(repo, "status", "--porcelain") == ""


def test_the_branch_tip_and_its_reflog_are_unmoved(tmp_path: Path) -> None:
    """D.475: the branch keeps its tip and every commit its reflog names."""
    repo = _stopped(tmp_path)
    before = _branch(repo)
    assert _subject().abandon_rebase(repo).outcome == "aborted"
    assert _branch(repo) == before


def test_a_merge_in_progress_is_refused_untouched(tmp_path: Path) -> None:
    """D.475: a held merge is merge:abort's to leave, so this refuses it and moves nothing."""
    repo = _diverged(tmp_path)
    _git(repo, "merge", "main", check=False)
    assert conflicts(repo).operation == "merge"
    head = _git(repo, "rev-parse", "HEAD")
    assert _subject().abandon_rebase(repo).outcome == "refused"
    assert conflicts(repo).operation == "merge"
    assert _git(repo, "rev-parse", "HEAD") == head


def test_no_operation_in_progress_is_refused(tmp_path: Path) -> None:
    """D.475: with no rebase stopped there is nothing to abandon, and that is no success."""
    repo = _repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")
    assert _subject().abandon_rebase(repo).outcome == "refused"
    assert _git(repo, "rev-parse", "HEAD") == head
