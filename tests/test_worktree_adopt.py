# tests/test_worktree_adopt.py
"""worktree:adopt continues a branch origin holds in a new worktree that tracks it (D.564).

GIT IS FAKED AT worktree.py'S OWN SEAMS, as test_worktree_claim.py fakes them, so no proof adds a
worktree to this repository or fetches from its origin.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree
import worktree_request
from spine import Decision

SHA = "4d1602ab2561875a2ab57a1b531255083cc8da30"
OTHER = "9" * 40
HELD = f"{SHA}\\trefs/heads/feature/taken\\n"
UPSTREAM = ("branch", "--set-upstream-to=origin/feature/taken", "feature/taken")


def _fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, held: str, local: str | None
) -> list[tuple[str, ...]]:
    """Origin holds what held lists; the local branch is at local, or absent when None."""
    calls: list[tuple[str, ...]] = []

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:2] == ("ls-remote", "--heads"):
            return subprocess.CompletedProcess(list(args), 0, held, "")
        if args[:2] == ("rev-parse", "--verify"):
            found = 1 if local is None else 0
            return subprocess.CompletedProcess(list(args), found, local or "", "")
        if args[:2] == ("merge-base", "--is-ancestor"):
            contained = 0 if local == SHA else 1
            return subprocess.CompletedProcess(list(args), contained, "", "")
        raise AssertionError(f"the fake git does not recognise git_run{args}")

    def git(*args: str, **_: object) -> str:
        calls.append(args)
        if args[0] in {"fetch", "branch"}:
            return ""
        raise AssertionError(f"the fake git does not recognise _git{args}")

    def filled(_root: Path, path: Path, branch: str | None, start: str, *_: object) -> None:
        calls.append(("worktree", "add", str(branch), str(path), start))
        path.mkdir()

    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / f"hub-{slug}")
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", git)
    monkeypatch.setattr(worktree, "add_filled", filled)
    # FAKED AT worktree.py'S OWN SEAM, never by replacing subprocess.run process-wide:
    # the spine runs real OPA through subprocess, so runs.worktree_adopt judges (D.564).
    monkeypatch.setattr(worktree, "provision", lambda _path: (False, True))
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    return calls


def _added(calls: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
    return [call for call in calls if call[:2] == ("worktree", "add")]


def test_an_origin_branch_is_adopted_at_origins_tip_and_tracks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.564: the worktree starts at origin's branch, and the branch tracks it."""
    calls = _fake(tmp_path, monkeypatch, held=HELD, local=None)
    assert worktree.cmd_adopt("taken") == 0
    path = str(tmp_path / "hub-taken")
    assert _added(calls) == [("worktree", "add", "feature/taken", path, "origin/feature/taken")]
    assert UPSTREAM in [call[:3] for call in calls], calls


def test_a_branch_origin_does_not_hold_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.564: nothing is adopted that origin does not hold, before any worktree exists."""
    calls = _fake(tmp_path, monkeypatch, held="", local=None)
    with pytest.raises(worktree.AdoptRefusedError, match="origin does not hold feature/taken"):
        worktree.cmd_adopt("taken")
    assert _added(calls) == [], calls


def test_a_local_branch_that_diverged_from_origin_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.564: a local branch origin's tip does not contain is never overwritten by adopting."""
    calls = _fake(tmp_path, monkeypatch, held=HELD, local=OTHER)
    with pytest.raises(worktree.AdoptRefusedError, match="diverged"):
        worktree.cmd_adopt("taken")
    assert _added(calls) == [], calls
