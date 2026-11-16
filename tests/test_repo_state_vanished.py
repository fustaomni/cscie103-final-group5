# tests/test_repo_state_vanished.py
"""A worktree removed while repo:state observes it is reported prunable (D.492).

D.442 and D.443 cover a worktree whose directory was already gone when git listed it.
A directory removed after the listing and before the counting still made git fail to
start there, so one removal racing an observation failed the whole observation.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import repo_report
from gitenv import git
from repo_state import RepositoryState, gather

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


def test_a_worktree_removed_during_observation_is_reported_prunable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The listing names the worktree; it is gone before anything runs inside it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "develop", cwd=repo)
    git(*IDENTITY, "commit", "-q", "--allow-empty", "-m", "start", cwd=repo)
    git("update-ref", "refs/remotes/origin/develop", "HEAD", cwd=repo)
    snapshot = tmp_path / "snapshot"
    git("worktree", "add", "-q", "--detach", str(snapshot), cwd=repo)
    listed = gather

    def listed_then_removed(root: Path) -> RepositoryState:
        state = listed(root)
        names = {worktree.path.name: worktree.prunable for worktree in state.worktrees}
        # THE RACE'S PRECONDITION (D.76): listed as live, so only the removal explains it.
        assert names.get("snapshot") is False, names
        shutil.rmtree(snapshot)
        return state

    monkeypatch.setattr(repo_report, "gather", listed_then_removed)
    report = repo_report.observe(repo)
    assert [Path(path).name for path in report.prunable] == ["snapshot"], report
    assert [Path(worktree.path).name for worktree in report.worktrees] == ["repo"], report
