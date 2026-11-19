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
    """D.425: the new branch is claimed through the one publication once set up (D.524)."""
    _fake(tmp_path, monkeypatch, "")
    claimed: list[str] = []

    def claim(_path: Path, branch: str) -> bool:
        claimed.append(branch)
        return True

    from types import SimpleNamespace

    trusted = SimpleNamespace(config="mise.toml", trusted=True)
    monkeypatch.setattr(worktree, "setup_environment", dict)
    monkeypatch.setattr(worktree, "_trust", lambda _path: trusted)
    monkeypatch.setattr("machine_trust.trust_environments", lambda _path: ())
    monkeypatch.setattr("subprocess.run", lambda *a, **_: subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(worktree, "claim", claim, raising=False)
    assert worktree.cmd_add("fresh") == 0
    assert claimed == ["feature/fresh"], claimed


def test_a_new_worktree_is_set_up_before_its_branch_is_claimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.524: setup runs first, so the claim's push meets hooks that have their environment."""
    from types import SimpleNamespace

    _fake(tmp_path, monkeypatch, "")
    order: list[str] = []

    def setup(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        order.append("setup")
        return subprocess.CompletedProcess([], 0, "", "")

    def claim(_path: Path, _branch: str) -> bool:
        order.append("claim")
        return True

    trusted = SimpleNamespace(config="mise.toml", trusted=True)
    monkeypatch.setattr(worktree, "setup_environment", dict)
    monkeypatch.setattr(worktree, "_trust", lambda _path: trusted)
    monkeypatch.setattr("machine_trust.trust_environments", lambda _path: ())
    monkeypatch.setattr("subprocess.run", setup)
    monkeypatch.setattr(worktree, "claim", claim)
    assert worktree.cmd_add("fresh") == 0
    assert order == ["setup", "claim"], order
