# tests/test_worktree_claim.py
"""worktree:add claims its branch on origin as it is cut, and refuses one origin holds (D.425).

GIT IS FAKED AT worktree.py'S OWN SEAMS, as test_worktree_inspect.py fakes them, so no proof
adds a worktree to this repository or pushes to its origin.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree

SHA = "4d1602ab2561875a2ab57a1b531255083cc8da30"


class _StoppedError(Exception):
    """Raised where setup would begin, so a proof ends before anything runs."""


def _fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:2] == ("ls-remote", "--heads"):
            return subprocess.CompletedProcess(list(args), 0, held, "")
        raise AssertionError(f"the fake git does not recognise git_run{args}")

    def git(*args: str, **_: object) -> str:
        calls.append(args)
        if args[:2] == ("fetch", "origin"):
            return ""
        if args[:3] == ("worktree", "add", "-b"):
            Path(args[4]).mkdir()
            return ""
        raise AssertionError(f"the fake git does not recognise _git{args}")

    def stopped(*_: object, **__: object) -> object:
        raise _StoppedError

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / f"hub-{slug}")
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", git)

    def filled(_root: Path, path: Path, flags: tuple[str, ...], start: str, *_: object) -> None:
        calls.append(("worktree", "add", *flags, str(path), start))
        path.mkdir()

    monkeypatch.setattr(worktree, "setup_environment", stopped)
    # PATCHED WHERE WORKTREE USES IT (D.425): the real add_filled registered hub-fresh in ROOT.
    monkeypatch.setattr(worktree, "add_filled", filled)
    return calls


def test_a_slug_whose_branch_origin_holds_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.425: a branch origin already holds is never cut again, before any worktree exists."""
    calls = _fake(tmp_path, monkeypatch, f"{SHA}\trefs/heads/feature/taken\n")
    with pytest.raises(SystemExit, match="origin already holds"):
        worktree.cmd_add("taken")
    from nonvacuous import nonempty

    assert not any(call[:2] == ("worktree", "add") for call in nonempty(calls)), calls


def test_a_new_branch_is_on_origin_once_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.425: the new branch is claimed through the one publication before setup begins."""
    _fake(tmp_path, monkeypatch, "")
    claimed: list[str] = []

    def claim(_path: Path, branch: str) -> bool:
        claimed.append(branch)
        return True

    monkeypatch.setattr(worktree, "claim", claim, raising=False)
    with pytest.raises(_StoppedError):
        worktree.cmd_add("fresh")
    assert claimed == ["feature/fresh"], claimed
