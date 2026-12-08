# tests/test_prs_status.py
"""F.175: prs:status reads every open pull request on GitHub as typed data.

With six pull requests gating at once there was no task that read every open pull request's
checks and merge state, only pr:logs for one branch. prs:status asks gh for the open pull
requests (number, head branch and sha, merge state, status checks) and GitHub's GraphQL
mergeQueue for each queued entry's position and state, and refuses, naming the command, an
answer gh cannot give or that does not parse. Only gh is faked, as pr:checks' tests do.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

import prs_status
import repo_state
from contract_base import Reading

OPEN = [
    {
        "number": 417,
        "headRefName": "feature/template-trailers-v2",
        "headRefOid": "fd920a884a89",
        "mergeStateStatus": "BLOCKED",
        "statusCheckRollup": [
            {
                "__typename": "CheckRun",
                "name": "quality gate",
                "status": "COMPLETED",
                "conclusion": "FAILURE",
            },
            {"__typename": "StatusContext", "context": "GitGuardian", "state": "SUCCESS"},
        ],
    },
    {
        "number": 431,
        "headRefName": "feature/prs-status",
        "headRefOid": "abc123",
        "mergeStateStatus": "CLEAN",
        "statusCheckRollup": [],
    },
]

QUEUE = {
    "data": {
        "repository": {
            "mergeQueue": {
                "entries": {
                    "nodes": [
                        {"position": 1, "state": "AWAITING_CHECKS", "pullRequest": {"number": 431}}
                    ]
                }
            }
        }
    }
}


EMPTY_QUEUE = {"data": {"repository": {"mergeQueue": None}}}


def _gh(listing: str, queue: str, code: int = 0) -> Callable[[list[str]], tuple[int, str]]:
    def gh(args: list[str]) -> tuple[int, str]:
        if args[:2] == ["pr", "list"]:
            return code, listing
        if args[:2] == ["api", "graphql"]:
            return 0, queue
        return 1, ""

    return gh


class _Outcome(Reading):
    """The command-outcome envelope prs:status prints: only what these proofs read."""

    command: str
    outcome: str
    code: str
    message: str


class _Read(_Outcome):
    data: prs_status.PrsStatus


def _printed(
    gh: Callable[[list[str]], tuple[int, str]], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = prs_status.main([], gh=gh)
    printed = capsys.readouterr().out.strip()
    _, end = json.JSONDecoder().raw_decode(printed)
    return code, printed[:end]


def test_every_open_pull_request_is_listed_with_its_checks_and_merge_state(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, printed = _printed(_gh(json.dumps(OPEN), json.dumps(QUEUE)), capsys)
    assert code == 0, printed
    read = _Read.model_validate_json(printed)
    assert read.command == "prs:status"
    assert read.data.contract == "prs-status/v1"
    pulls = {pull.number: pull for pull in read.data.pulls}
    assert set(pulls) == {417, 431}
    blocked = pulls[417]
    assert blocked.head_branch == "feature/template-trailers-v2"
    assert blocked.head_sha == "fd920a884a89"
    assert blocked.merge_state == "BLOCKED"
    assert blocked.queue is None
    checks = {check.name: check for check in blocked.checks}
    assert checks["quality gate"].conclusion == "FAILURE"
    assert checks["GitGuardian"].conclusion == "SUCCESS"
    assert pulls[431].queue == prs_status.Queued(position=1, state="AWAITING_CHECKS")


@pytest.mark.parametrize(
    ("listing", "code"),
    [("", 1), ("not json", 0), (json.dumps([{"number": "x"}]), 0)],
    ids=["gh-failed", "not-json", "wrong-shape"],
)
def test_an_unreadable_answer_is_refused_naming_the_command(
    listing: str, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code, printed = _printed(_gh(listing, json.dumps(QUEUE), code), capsys)
    assert exit_code != 0, printed
    refused = _Outcome.model_validate_json(printed)
    assert refused.outcome == "refused"
    assert refused.code == "github_unreadable"
    assert "gh pr list" in refused.message


def test_the_queue_read_names_the_integration_branch(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Only develop's queue holds the entry: a query naming no branch reads none."""

    def gh(args: list[str]) -> tuple[int, str]:
        if args[:2] == ["pr", "list"]:
            return 0, json.dumps(OPEN)
        named = f"branch={repo_state.INTEGRATION_BRANCH}" in args
        return 0, json.dumps(QUEUE if named else EMPTY_QUEUE)

    code, printed = _printed(gh, capsys)
    assert code == 0, printed
    read = _Read.model_validate_json(printed)
    queued = {pull.number: pull.queue for pull in read.data.pulls}
    assert queued[431] == prs_status.Queued(position=1, state="AWAITING_CHECKS")
