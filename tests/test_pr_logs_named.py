# tests/test_pr_logs_named.py
"""pr:logs reads the run on the head being merged, and ci:state names only an open PR (F.166).

A failed run on an older head of the branch hid the merge queue's failure of the head being
merged: pr:logs asked for the branch's newest failed run, whatever its sha. Given a number it
now resolves that pull request's head sha; given none it reads the current branch's head sha;
either way only runs on that sha are read. ONLY THE PROCESS IS STUBBED, as test_pr_logs does.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from ci_state import main as ci_state
from pr_logs import main

LOG = "quality gate\tmise run check\t2026-12-07T22:11:35.0000000Z FAILED: load bearing tally\n"
STALE = {"databaseId": 9, "headSha": "old0", "url": "https://example.invalid/9", "headBranch": "b"}
HEAD = {"databaseId": 5, "headSha": "head1", "url": "https://example.invalid/5", "headBranch": "b"}


def _fake(
    on_head: list[dict[str, object]], pull: dict[str, object] | None
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """A stale failure on the branch; the head's own failures; the named pull request, or none."""

    def fake(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        code, output = 0, ""
        if args[:3] == ["gh", "run", "list"] and "--commit" in args:
            output = json.dumps(on_head)
        elif args[:3] == ["gh", "run", "list"] and "--branch" in args:
            output = json.dumps([STALE])
        elif args[:3] == ["gh", "run", "list"]:
            output = "[]"
        elif args[:3] == ["gh", "pr", "view"]:
            code, output = (1, "") if pull is None else (0, json.dumps(pull))
        elif args[:3] == ["gh", "run", "view"] and "--log-failed" in args:
            output = LOG
        elif args[:3] == ["gh", "run", "view"]:
            output = '{"jobs": []}'
        elif "rev-parse" in args and "--abbrev-ref" in args:
            output = "feature/probe\n"
        elif "rev-parse" in args:
            output = "head1\n"
        return subprocess.CompletedProcess(args, code, output, "no pull requests" if code else "")

    return fake


def _read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str] | None = None
) -> tuple[int, dict[str, object]]:
    code = main(ledger=tmp_path / "ledger.jsonl", signer=None, argv=argv)
    outcome = json.loads(capsys.readouterr().out)
    assert isinstance(outcome, dict), outcome
    return code, outcome


def _data(outcome: dict[str, object]) -> dict[str, object]:
    data = outcome["data"]
    assert isinstance(data, dict), outcome
    return data


def test_a_named_pull_request_is_read_on_its_own_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """pr:logs 417 reads the run on #417's head sha, not the branch's older failure."""
    pull = {"number": 417, "headRefName": "feature/probe", "headRefOid": "head1"}
    monkeypatch.setattr(subprocess, "run", _fake([HEAD], pull))
    code, outcome = _read(tmp_path, capsys, ["417"])
    assert code == 0, outcome
    assert outcome["code"] == "ci_failure_read", outcome
    assert _data(outcome)["run_id"] == 5, outcome
    assert _data(outcome)["head_sha"] == "head1", outcome


def test_a_number_that_names_no_pull_request_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A number gh cannot resolve is refused by its code, never read as the current branch."""
    monkeypatch.setattr(subprocess, "run", _fake([HEAD], None))
    code, outcome = _read(tmp_path, capsys, ["9999"])
    assert code != 0, outcome
    assert outcome["code"] == "pull_request_unresolved", outcome


def test_no_number_reads_the_current_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no number the current branch is read, on the sha its HEAD names."""
    monkeypatch.setattr(subprocess, "run", _fake([HEAD], None))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert _data(outcome)["branch"] == "feature/probe", outcome
    assert _data(outcome)["run_id"] == 5, outcome


def test_no_number_reads_only_runs_on_the_branch_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failure on an older head is not the head's failure: nothing on head1 failed."""
    monkeypatch.setattr(subprocess, "run", _fake([], None))
    code, outcome = _read(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome["code"] == "no_failed_run", outcome


def test_a_merged_pull_request_is_not_reported_as_open(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """ci:state names a branch whose latest pull request merged as having no open one."""

    def gh(args: list[str]) -> tuple[int, str]:
        if args[:2] == ["pr", "view"]:
            merged = {"number": 418, "headRefOid": "head1", "state": "MERGED"}
            return 0, json.dumps(merged)
        return 1, ""

    ci_state([], gh=gh, status=lambda: "operational")
    outcome = json.loads(capsys.readouterr().out)
    assert isinstance(outcome, dict), outcome
    assert _data(outcome)["pr"] is None, outcome
