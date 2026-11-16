# tests/test_pr_merge.py
"""pr:merge verifies and merges an existing pull request by number (D.352).

Ported from cs1090a-recsys's pr:merge (RS.22): the same checks-verified merge as pr, for a pull
request this checkout never holds, so nothing is checked out and nothing is pushed. Here the
merge is the hub's own, through the merge queue; recsys's direct merge endpoint is not ported.
A pull request into any branch but develop is refused, an unread base included. GitHub cannot
take part in a proof, so the by-number read and the queue merge are injected, and the policy
judges what they report.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import pytest

from pr import MergeResult, PullRequest

_RUN = cast(Callable[..., subprocess.CompletedProcess[str]], subprocess.run)
LEAVES_THIS_CHECKOUT = {"push", "checkout", "switch"}


def _pull_request(state: str, base: str) -> PullRequest:
    return PullRequest.model_validate(
        {
            "number": 7,
            "state": state,
            "mergeStateStatus": "CLEAN",
            "url": "https://example.invalid/pull/7",
            "baseRefName": base,
        }
    )


def _no_gh_no_checkout(
    args: Sequence[str], *rest: object, **kwargs: object
) -> subprocess.CompletedProcess[str]:
    """subprocess.run, refusing gh and any git that pushes or checks out.

    Everything else runs as in production, opa included, so the policy is still evaluated.
    """
    program = Path(str(args[0])).name
    if program == "gh" or (program == "git" and LEAVES_THIS_CHECKOUT & set(args)):
        raise AssertionError(f"pr:merge ran {list(args)!r}")
    return _RUN(args, *rest, **kwargs)


def test_a_pr_is_merged_by_number_without_a_push(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.352: the number reaches the queue merge, and nothing is checked out or pushed."""
    from pr_merge import merge_existing

    monkeypatch.setattr(subprocess, "run", _no_gh_no_checkout)
    seen = iter([_pull_request("OPEN", "develop"), _pull_request("MERGED", "develop")])
    merged: list[int] = []

    def merge(number: int) -> MergeResult:
        merged.append(number)
        return MergeResult(merged=True, sha="0" * 40, message="merged by the merge queue")

    result = merge_existing(["7"], observe=lambda number: next(seen), merge=merge)
    assert result.outcome == "merged", result.message
    assert merged == [7]


def test_a_pull_request_behind_develop_is_enqueued(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.489: the queue merges a behind pull request onto the latest develop, so it is enqueued."""
    from pr_merge import merge_existing

    monkeypatch.setattr(subprocess, "run", _no_gh_no_checkout)
    behind = PullRequest.model_validate(
        {
            "number": 7,
            "state": "OPEN",
            "mergeStateStatus": "BEHIND",
            "url": "https://example.invalid/pull/7",
            "baseRefName": "develop",
        }
    )
    seen = iter([behind, _pull_request("MERGED", "develop")])
    merged: list[int] = []

    def merge(number: int) -> MergeResult:
        merged.append(number)
        return MergeResult(merged=True, sha="0" * 40, message="merged by the merge queue")

    result = merge_existing(["7"], observe=lambda number: next(seen), merge=merge)
    assert result.outcome == "merged", result.message
    assert merged == [7]


def test_a_pr_not_into_develop_is_refused() -> None:
    """D.352: a pull request into main is refused, and the merge is never asked for."""
    from pr_merge import merge_existing

    merged: list[int] = []

    def merge(number: int) -> MergeResult:
        merged.append(number)
        return MergeResult(merged=True, sha="0" * 40, message="merged")

    result = merge_existing(
        ["7"], observe=lambda number: _pull_request("OPEN", "main"), merge=merge
    )
    assert result.outcome == "refused"
    assert "ERR_PR_MERGE_BASE" in result.message
    assert merged == []


@pytest.mark.parametrize("argv", [[], ["abc"], ["0"], ["7", "8"]])
def test_not_a_number_is_refused_before_github_is_asked(argv: list[str]) -> None:
    """D.352: anything but one positive integer is refused, and GitHub is never read."""
    from pr_merge import merge_existing

    asked: list[int] = []

    def observe(number: int) -> PullRequest:
        asked.append(number)
        return _pull_request("OPEN", "develop")

    def merge(number: int) -> MergeResult:
        raise AssertionError("merged without a number")

    result = merge_existing(argv, observe=observe, merge=merge)
    assert result.outcome == "refused"
    assert "ERR_PR_MERGE_NOT_A_NUMBER" in result.message
    assert asked == []


def test_the_view_names_the_number_and_pr_keeps_its_own() -> None:
    """D.352: pr view <n> for pr:merge; pr's own view of this branch is unchanged."""
    from pr import PR_FIELDS, _view_args

    assert _view_args(7) == ["pr", "view", "7", "--json", PR_FIELDS]
    assert _view_args(None) == ["pr", "view", "--json", PR_FIELDS]
    assert "baseRefName" in PR_FIELDS.split(",")


def test_a_gate_pending_at_the_ceiling_ends_pr_merge_as_pending(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.364: pr:merge reports a gate still running at its ceiling as pending, exit 8."""
    import json

    import pr
    import pr_merge

    def pending(argv: Sequence[str]) -> None:
        raise pr.ChecksPendingError(("quality gate",), 1200)

    monkeypatch.setattr(pr_merge, "merge_existing", pending)
    assert pr_merge.main(["7"]) == 8
    envelope = json.loads(capsys.readouterr().out)
    assert (envelope["outcome"], envelope["code"]) == ("pending", "checks_pending"), envelope
