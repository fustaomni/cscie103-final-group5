# tests/test_pr_logs_queue.py
"""A pull request's failed merge-queue run is read when its branch has none (D.385).

pr:logs reads the current branch's latest failed run (D.18). A pull request can pass its own
checks and still be removed from the merge queue (D.331), whose run lives on
gh-readonly-queue/<base>/pr-<number>-<sha>, a branch pr:logs never listed. When the branch has
no failed run of its own, it now asks for the branch's pull request and reads that pull
request's latest failed merge_group run. ONLY THE PROCESS IS STUBBED, as test_pr_logs does.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from pr_logs import main

LOG = "quality gate\tmise run check\t2026-11-03T23:40:00.0000000Z FAILED: parity\n"
# What the faked git answers for rev-parse, so the head pr:logs resolves (F.176).
HEAD = "feature/back-merge"


def _queued(branch: str, number: int) -> str:
    return json.dumps(
        {
            "databaseId": number * 1000,
            "headSha": f"q{number}",
            "url": f"https://example.invalid/runs/{number}",
            "headBranch": f"gh-readonly-queue/develop/pr-{branch}-q{number}",
            "conclusion": "failure",
        }
    )


def _fake(
    queued: list[str], pull: int | None, parents: tuple[str, ...] = ("base", HEAD)
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """No failed run on the branch; the given queue runs; the branch's pull request, or none.

    Every queue run's head commit answers with the given parents (F.176): by default its merge
    holds the head pr:logs resolved, as a queue run of the current head does.
    """

    def fake(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        code, output = 0, ""
        if args[:3] == ["gh", "run", "list"] and "--commit" in args:
            output = "[]"
        elif args[:3] == ["gh", "run", "list"]:
            output = "[" + ", ".join(queued) + "]"
        elif args[:3] == ["gh", "pr", "view"]:
            code, output = (1, "") if pull is None else (0, json.dumps({"number": pull}))
        elif args[:3] == ["gh", "run", "view"] and "--log-failed" in args:
            output = LOG
        elif args[:3] == ["gh", "run", "view"]:
            output = '{"jobs": []}'
        elif args[:2] == ["gh", "api"]:
            output = json.dumps({"parents": [{"sha": parent} for parent in parents]})
        else:
            output = "feature/back-merge\n"
        return subprocess.CompletedProcess(args, code, output, "no pull requests" if code else "")

    return fake


def _read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, object]]:
    code = main(ledger=tmp_path / "ledger.jsonl", signer=None)
    outcome = json.loads(capsys.readouterr().out)
    assert isinstance(outcome, dict), outcome
    return code, outcome


def test_a_failed_queue_run_is_read_when_the_branch_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its own checks passed and the queue removed it: the queue's run is the one read."""
    queued = [_queued("299", 77), _queued("298", 76)]
    monkeypatch.setattr(subprocess, "run", _fake(queued, 299))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "ci_failure_read", outcome
    data = outcome["data"]
    assert isinstance(data, dict), outcome
    assert data["run_id"] == 77000, data


def test_a_queue_run_for_another_pull_request_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """pr-2990 is not pr-299: the match is the whole number, bounded by its dashes."""
    monkeypatch.setattr(subprocess, "run", _fake([_queued("2990", 90)], 299))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "no_failed_run", outcome


def test_a_branch_without_a_pull_request_reads_no_queue_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch never published has no queue run; that is no failure to read, not a crash."""
    monkeypatch.setattr(subprocess, "run", _fake([_queued("299", 77)], None))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "no_failed_run", outcome


def test_a_queue_run_left_by_an_older_head_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.176: the queue run merged an older head, so it is not the current head's failure."""
    older = _fake([_queued("299", 77)], 299, ("base", "0c993e9"))
    monkeypatch.setattr(subprocess, "run", older)
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "no_failed_run", outcome


def test_a_queue_run_whose_merge_holds_the_head_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.176: one of the queue run's head commit's parents is the head, so it is read."""
    monkeypatch.setattr(subprocess, "run", _fake([_queued("299", 77)], 299, ("base", HEAD)))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "ci_failure_read", outcome
    data = outcome["data"]
    assert isinstance(data, dict), outcome
    assert data["run_id"] == 77000, data


def _ended(branch: str, number: int, conclusion: str) -> str:
    """A queue run as gh run list answers once conclusion is asked for (F.221)."""
    run = json.loads(_queued(branch, number))
    assert isinstance(run, dict), run
    return json.dumps({**run, "conclusion": conclusion})


def test_an_evicted_pull_request_names_its_failed_merge_group_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.221: the queue run timed out, which evicts as surely as a failure, so it is read."""
    queued = [_ended("299", 78, "success"), _ended("299", 77, "timed_out")]
    monkeypatch.setattr(subprocess, "run", _fake(queued, 299))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "ci_failure_read", outcome
    data = outcome["data"]
    assert isinstance(data, dict), outcome
    assert data["run_id"] == 77000, data


def test_a_queue_run_that_succeeded_is_never_read_as_the_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.221: a merge-queue run that passed explains no eviction, so it is never the one read."""
    monkeypatch.setattr(subprocess, "run", _fake([_ended("299", 78, "success")], 299))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "no_failed_run", outcome
