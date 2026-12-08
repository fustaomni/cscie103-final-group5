# tests/test_worktree_inspect.py
"""worktree:inspect reads a tag or commit, detached, with no branch and no setup (D.503).

template:setup (D.487) was built and proven as D.297, then archived as a tag when its id was
taken; no task could read files at a ref, so retired work could only be rebuilt. An inspection
is a detached checkout beside the hub that source:port reads, and worktree:remove removes it.

GIT IS FAKED AT worktree.py'S OWN SEAMS, every call recorded, as test_worktree_remove.py does:
its git runs in the hub itself, so a real worktree add would add to this repository. The fake
refuses any call it does not recognise, so no proof passes on an unexpected command.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import worktree
from nonvacuous import nonempty

REF = "archive/feature/template-setup-d297"
SHA = "4d1602ab2561875a2ab57a1b531255083cc8da30"


class FakeGit:
    """worktree.py's git seams, faked: every call recorded, any unknown call refused."""

    def __init__(self, main: Path) -> None:
        self.main = main
        self.calls: list[tuple[str, ...]] = []
        self.detached: list[Path] = []

    def git_run(self, *args: str, **_: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if args[:3] == ("rev-parse", "--verify", "--quiet"):
            ref = args[-1].removesuffix("^{commit}")
            code, out = (0, SHA) if ref == REF else (1, "")
            return subprocess.CompletedProcess(list(args), code, out, "")
        if args[:2] == ("merge-base", "--is-ancestor") or args[:2] == ("branch", "-d"):
            return subprocess.CompletedProcess(list(args), 1, "", "no such branch")
        raise AssertionError(f"the fake git does not recognise git_run{args}")

    def git(self, *args: str, **_: object) -> str:
        self.calls.append(args)
        if args[:2] == ("fetch", "origin") or args == ("worktree", "prune"):
            return ""
        if args[:3] == ("worktree", "add", "--detach"):
            self.detached.append(Path(args[3]))
            Path(args[3]).mkdir()
            return ""
        if args[:2] == ("worktree", "remove"):
            return ""
        raise AssertionError(f"the fake git does not recognise _git{args}")

    def add_filled(
        self, _root: Path, path: Path, branch: str | None, revision: str, _provision: object
    ) -> str | None:
        """The fill worktree.py adds through (D.500), recorded as the add it performs."""
        mode = ("--detach",) if branch is None else ("-b", branch)
        self.calls.append(("worktree", "add", *mode, str(path), revision))
        self.detached.append(path)
        path.mkdir()
        return None

    def worktrees(self) -> list[dict[str, str]]:
        main = {"worktree": str(self.main), "HEAD": SHA, "branch": "refs/heads/develop"}
        inspections = [
            {"worktree": str(path), "HEAD": SHA, "detached": ""} for path in self.detached
        ]
        return [main, *inspections]


def _fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeGit:
    main = tmp_path / "hub"
    main.mkdir()
    fake = FakeGit(main)
    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / f"hub-{slug}")
    monkeypatch.setattr(worktree, "git_run", fake.git_run)
    monkeypatch.setattr(worktree, "_git", fake.git)
    monkeypatch.setattr(worktree, "add_filled", fake.add_filled)
    monkeypatch.setattr(worktree, "parse_worktrees", fake.worktrees)
    return fake


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> tuple[int | str | None, str]:
    """worktree.py's own entry point, with its exit code and any message it stopped with."""
    monkeypatch.setattr(sys, "argv", ["worktree.py", *argv])
    try:
        return worktree.main(), ""
    except SystemExit as stopped:
        return stopped.code, str(stopped.code)


def _forbidden(*_: object, **__: object) -> object:
    raise AssertionError("an inspection ran setup or trust")


def test_an_inspection_is_checked_out_detached_at_the_named_ref(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.503: the ref is resolved to its commit, and that commit is checked out detached."""
    fake = _fake(monkeypatch, tmp_path)
    code, message = _run(monkeypatch, "inspect", "probe", REF)
    assert code == 0, message
    path = tmp_path / "hub-inspect-probe"
    assert ("worktree", "add", "--detach", str(path), SHA) in fake.calls, fake.calls


def test_an_inspection_creates_no_branch_and_runs_no_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.503: nothing executes from an old revision, and nothing can be pushed from it."""
    fake = _fake(monkeypatch, tmp_path)
    # THE STANDARD MODULE ITSELF, the object worktree.py's own import names: reaching it through
    # worktree would rely on a re-export strict typing refuses, and patch nothing different.
    monkeypatch.setattr(subprocess, "run", _forbidden)
    monkeypatch.setattr(worktree, "_trust", _forbidden)
    code, message = _run(monkeypatch, "inspect", "probe", REF)
    assert code == 0, message
    assert not any("-b" in call or "-B" in call for call in nonempty(fake.calls)), fake.calls
    assert fake.detached == [tmp_path / "hub-inspect-probe"], fake.calls


def test_an_unknown_ref_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D.503: a ref that names no commit is refused by name, before any worktree is added."""
    fake = _fake(monkeypatch, tmp_path)
    unknown = "archive/feature/no-such-work"
    code, message = _run(monkeypatch, "inspect", "probe", unknown)
    assert code not in (0, None), message
    assert unknown in message and "usage" not in message, message
    assert fake.detached == [], fake.calls


def test_an_occupied_path_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D.503: an existing folder is never overwritten or reused."""
    fake = _fake(monkeypatch, tmp_path)
    (tmp_path / "hub-inspect-probe").mkdir()
    code, message = _run(monkeypatch, "inspect", "probe", REF)
    assert code not in (0, None), message
    assert "already exists" in message, message
    assert fake.detached == [], fake.calls


def test_worktree_remove_removes_an_inspection_and_no_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.503: a detached worktree is removed, and no branch is proven, kept or deleted."""
    fake = _fake(monkeypatch, tmp_path)
    path = tmp_path / "hub-inspect-probe"
    path.mkdir()
    fake.detached.append(path)
    assert worktree.cmd_remove("inspect-probe") == 0
    assert ("worktree", "remove", str(path)) in fake.calls, fake.calls
    branchy = [call for call in nonempty(fake.calls) if call[:1] in {("branch",), ("merge-base",)}]
    assert branchy == [], fake.calls
