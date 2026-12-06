# tests/test_pr_head_dispatch.py
"""pr dispatches the gate on a pull request's head when no gate run registers (F.111).

An app's check registering first ended the wait for checks to appear while the required
quality gate never ran, so pr waited out its whole ceiling. These proofs pin the fallback:
one dispatch from the base for the head commit when no ci.yml run exists on it, none when one
does, and the head commit named in the read that decides.
"""

from __future__ import annotations

import json

import pytest

import pr

HEAD = "e" * 40
BRANCH = "feature/head"
BASE = "develop"


class _HeadReads:
    """gh_read's answers for one pull request's head and a count of gate runs on it."""

    def __init__(self, runs: int) -> None:
        self.runs = runs
        self.asked: list[str] = []

    def __call__(self, *args: str) -> str:
        joined = " ".join(args)
        self.asked.append(joined)
        if args[:2] == ("pr", "view"):
            pull = {"headRefName": BRANCH, "headRefOid": HEAD, "baseRefName": BASE}
            return json.dumps(pull)
        if "actions/workflows/ci.yml/runs" in joined:
            return '{"total_count": ' + str(self.runs) + ', "workflow_runs": []}'
        raise AssertionError(joined)


def _recorded(
    monkeypatch: pytest.MonkeyPatch, runs: int
) -> tuple[list[tuple[str, ...]], _HeadReads]:
    """Route pr's reads to the fake and record every write it attempts."""
    dispatched: list[tuple[str, ...]] = []

    def record(*args: str, check: bool = True) -> str:
        dispatched.append(args)
        return ""

    reads = _HeadReads(runs)
    monkeypatch.setattr(pr, "gh_read", reads)
    monkeypatch.setattr(pr, "gh", record)
    monkeypatch.setattr(pr, "poll_delay", lambda: 0.0)
    return dispatched, reads


def test_a_head_with_no_run_is_dispatched_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """No gate run on the head after the grace: ci.yml is dispatched from the base, once."""
    dispatched, _ = _recorded(monkeypatch, 0)
    assert pr.dispatch_head_gate(7, grace=0.0)
    sent = ("workflow", "run", "ci.yml", "--ref", BASE, "-f", f"head={HEAD}")
    assert dispatched == [sent], dispatched


def test_a_head_with_a_run_is_not_dispatched(monkeypatch: pytest.MonkeyPatch) -> None:
    """A gate run already on the head is the gate, so nothing is dispatched."""
    dispatched, _ = _recorded(monkeypatch, 1)
    assert not pr.dispatch_head_gate(7, grace=0.0)
    assert dispatched == [], dispatched


def test_the_dispatch_names_the_head_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """The decision reads the pull request's own head and counts runs on that commit."""
    _, reads = _recorded(monkeypatch, 0)
    pr.dispatch_head_gate(7, grace=0.0)
    assert "pr view 7 --json headRefName,headRefOid,baseRefName" in reads.asked, reads.asked
    assert any(f"head_sha={HEAD}" in asked for asked in reads.asked), reads.asked
