# tests/test_pr_nothing_ahead.py
"""pr refuses a branch with nothing ahead, and names a pull request from its own commits (F.143).

Each refusal is driven through pr's own entry points with git answered by a fake, and the
outcome is read through command-outcome/v1, so a pass shows the rule firing, not merely passing.
"""

from __future__ import annotations

import subprocess

import pytest

import pr
from command_outcome import CommandOutcome

Answer = subprocess.CompletedProcess[str]
OWN = "feat(x): the branch's own change\n\nPlan-Step: F.1\n"
MERGE = "chore(merge): merge develop into feature/x\n"


def _answer(stdout: str, code: int = 0) -> Answer:
    stderr = "" if code == 0 else "fatal: bad revision"
    return subprocess.CompletedProcess(args=["git"], returncode=code, stdout=stdout, stderr=stderr)


def _unpublishable(*_: object, **__: object) -> object:
    raise AssertionError("a branch with nothing ahead reached publication")


def test_a_branch_with_nothing_ahead_is_refused_before_the_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.143: zero commits ahead of origin/develop refuses as nothing_ahead, never publishing."""

    def fake(*args: str, **_: object) -> Answer:
        if args[:1] == ("rev-parse",):
            return _answer("feature/empty\n")
        if args == pr.FETCH:
            return _answer("")
        if args[:2] == ("rev-list", "--count"):
            return _answer("0\n")
        raise AssertionError(args)

    monkeypatch.setattr(pr, "git", fake)
    monkeypatch.setattr(pr, "_publish", _unpublishable)
    code = pr.main()
    said = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert (code, said.code) == (2, "nothing_ahead"), said


def test_a_count_git_cannot_give_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.143: a count git refuses to give stops pr, naming why; it is never read as zero."""

    def fake(*args: str, **_: object) -> Answer:
        return _answer("", code=128)

    monkeypatch.setattr(pr, "git", fake)
    with pytest.raises(SystemExit, match="could not count the commits ahead"):
        pr.commits_ahead()


def test_the_title_is_the_branchs_own_commit_never_one_develop_brought(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.143: the title is the newest non-merge commit in origin/develop..HEAD."""
    seen: list[tuple[str, ...]] = []

    def fake(*args: str, **_: object) -> Answer:
        seen.append(args)
        return _answer(OWN if "--no-merges" in args else MERGE)

    monkeypatch.setattr(pr, "git", fake)
    assert pr.head_message() == ("feat(x): the branch's own change", "Plan-Step: F.1")
    assert seen[0][-1] == f"{pr.BASE}..HEAD", seen


def test_a_back_merge_branch_is_named_from_its_own_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.143: a branch whose own commits are all merges is named from its newest merge."""

    def fake(*args: str, **_: object) -> Answer:
        return _answer("" if "--no-merges" in args else MERGE)

    monkeypatch.setattr(pr, "git", fake)
    assert pr.head_message()[0] == "chore(merge): merge develop into feature/x"
