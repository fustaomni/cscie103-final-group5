# tests/test_pr_fetch_first.py
"""pr fetches origin develop before it counts what a branch holds ahead of it (F.274).

git is answered by a fake that refuses any count taken before the fetch, so a pass shows the
count reading BASE as origin holds it, and a failed fetch refusing before anything is counted.
"""

from __future__ import annotations

import subprocess

import pytest

import pr
from command_outcome import CommandOutcome

Answer = subprocess.CompletedProcess[str]
FETCH = ("fetch", "origin", "develop")


def _answer(stdout: str, code: int = 0) -> Answer:
    stderr = "" if code == 0 else "fatal: unable to access origin"
    return subprocess.CompletedProcess(args=["git"], returncode=code, stdout=stdout, stderr=stderr)


def _unpublishable(*_: object, **__: object) -> object:
    raise AssertionError("a branch develop already holds reached publication")


def test_a_branch_develop_already_holds_is_nothing_ahead_after_the_fetch(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.274: a branch the queue merged is counted only after the fetch, so nothing is ahead."""
    seen: list[tuple[str, ...]] = []

    def fake(*args: str, **_: object) -> Answer:
        seen.append(args)
        if args[:1] == ("rev-parse",):
            return _answer("feature/merged\n")
        if args == FETCH:
            return _answer("")
        if args[:2] == ("rev-list", "--count"):
            if FETCH not in seen:
                raise AssertionError("counted against a develop this clone had not fetched")
            return _answer("0\n")
        raise AssertionError(args)

    monkeypatch.setattr(pr, "git", fake)
    monkeypatch.setattr(pr, "_publish", _unpublishable)
    code = pr.main()
    said = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert (code, said.code) == (2, "nothing_ahead"), said
    assert seen.index(FETCH) < next(i for i, a in enumerate(seen) if a[:1] == ("rev-list",))


def test_a_failed_fetch_is_refused_before_anything_is_counted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.274: a fetch origin refuses stops pr as base_unfetched, naming git's own reason."""

    def fake(*args: str, **_: object) -> Answer:
        if args[:1] == ("rev-parse",):
            return _answer("feature/x\n")
        if args[:1] == ("fetch",):
            return _answer("", code=128)
        raise AssertionError(args)

    monkeypatch.setattr(pr, "git", fake)
    monkeypatch.setattr(pr, "_publish", _unpublishable)
    code = pr.main()
    said = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert (code, said.code) == (2, "base_unfetched"), said
    assert "unable to access origin" in said.message, said
