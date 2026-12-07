"""The merge queue merges by merge commit, CI serves it, and pr enqueues (D.331).

A required merge queue refuses the direct merge pr used (HTTP 405), and a queue CI never runs
for merges nothing. These proofs pin both halves, and the lineage the queue's merge must keep.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import pr
from pr import PullRequest, Readiness

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"
BASE = "a" * 40
HEAD = "b" * 40
MERGED = "c" * 40


def test_ci_runs_on_merge_group() -> None:
    """Without merge_group a queued pull request's checks never start, and nothing merges."""
    lines = CI.read_text(encoding="utf-8").splitlines()
    block: list[str] = []
    for line in lines[lines.index("on:") + 1 :]:
        if line and not line.startswith(" "):
            break
        block.append(line)
    assert "  merge_group:" in block, block


def _settled() -> PullRequest:
    """A settled pull request in GitHub's own shape, read as pr reads it (the house form)."""
    return PullRequest.model_validate(
        {
            "number": 7,
            "state": "OPEN",
            "mergeStateStatus": "CLEAN",
            "url": "u",
            "statusCheckRollup": [{"name": "quality gate", "conclusion": "SUCCESS"}],
        }
    )


def test_a_queue_protected_base_is_enqueued_not_merged_directly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Under a required queue the direct merge is refused; pr enqueues the gated head instead."""
    enqueued: list[object] = []

    def never(number: int) -> pr.MergeResult:
        raise AssertionError(f"the direct merge was called for #{number} under a queue")

    target = pr.QueueTarget.model_validate(
        {"id": "PR_node", "headRefOid": HEAD, "isMergeQueueEnabled": True}
    )
    landed = pr.MergeCommit(oid=MERGED, parents=(BASE, HEAD))
    monkeypatch.setattr(pr, "wait_for_checks_to_register", lambda deadline: True)
    monkeypatch.setattr(pr, "wait_for_checks", lambda deadline: _settled())
    monkeypatch.setattr(pr, "readiness", lambda observed: Readiness(decision="merge"))
    monkeypatch.setattr(pr, "observe_queue", lambda number: target)
    monkeypatch.setattr(pr, "enqueue", enqueued.append)
    monkeypatch.setattr(pr, "dispatch_queue_gate", lambda number, base: False)
    monkeypatch.setattr(pr, "dispatch_head_gate", lambda number=None: False)
    monkeypatch.setattr(pr, "execute_merge", never)
    monkeypatch.setattr(pr, "await_queued_merge", lambda number: landed)
    result = pr.merge_when_green()
    assert enqueued == [target]
    assert result is not None and result.merged and result.sha == MERGED, result


def test_a_pull_request_already_queued_is_awaited_not_enqueued_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pull request already in the queue is waited on, never enqueued twice (D.449)."""

    def refused(target: pr.QueueTarget) -> None:
        raise AssertionError(f"{target.id} was enqueued again while already queued")

    target = pr.QueueTarget.model_validate(
        {
            "id": "PR_node",
            "headRefOid": HEAD,
            "isMergeQueueEnabled": True,
            "isInMergeQueue": True,
        }
    )
    landed = pr.MergeCommit(oid=MERGED, parents=(BASE, HEAD))
    monkeypatch.setattr(pr, "wait_for_checks_to_register", lambda deadline: True)
    monkeypatch.setattr(pr, "wait_for_checks", lambda deadline: _settled())
    monkeypatch.setattr(pr, "readiness", lambda observed: Readiness(decision="merge"))
    monkeypatch.setattr(pr, "observe_queue", lambda number: target)
    monkeypatch.setattr(pr, "enqueue", refused)
    monkeypatch.setattr(pr, "dispatch_queue_gate", lambda number, base: False)
    monkeypatch.setattr(pr, "dispatch_head_gate", lambda number=None: False)
    monkeypatch.setattr(pr, "await_queued_merge", lambda number: landed)
    result = pr.merge_when_green()
    assert result is not None and result.merged and result.sha == MERGED, result


def test_a_refused_enqueue_names_githubs_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused enqueue carries GitHub's own error, never only that it was refused (D.449)."""
    said = "GraphQL: Pull request is already in the merge queue (enqueuePullRequest)"

    def gh(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", said)

    # THE STDLIB MODULE ITSELF: pr only imports it, and imports are not re-exported.
    monkeypatch.setattr(subprocess, "run", gh)
    target = pr.QueueTarget.model_validate(
        {"id": "PR_node", "headRefOid": HEAD, "isMergeQueueEnabled": True}
    )
    with pytest.raises(SystemExit) as refused:
        pr.enqueue(target)
    assert said in str(refused.value), refused.value


def test_a_queued_merge_is_verified_as_a_merge_commit() -> None:
    """A merge commit keeps the gated head as a parent; a rewritten one does not, and is refused."""
    kept = pr.MergeCommit(oid=MERGED, parents=(BASE, HEAD))
    assert pr.verify_lineage(kept, HEAD) == kept
    rewritten = pr.MergeCommit(oid=MERGED, parents=(BASE,))
    with pytest.raises(SystemExit, match="lineage"):
        pr.verify_lineage(rewritten, HEAD)


def _poll(state: str, queued: bool, merged: bool = False, reason: str | None = None) -> str:
    """One answer to pr's merged query in GitHub's own shape, with its latest removal (D.335)."""
    pull: dict[str, object] = {"state": state, "isInMergeQueue": queued, "mergeCommit": None}
    if merged:
        pull["mergeCommit"] = {"oid": MERGED, "parents": {"nodes": [{"oid": BASE}, {"oid": HEAD}]}}
    pull["timelineItems"] = {"nodes": [] if reason is None else [{"reason": reason}]}
    return json.dumps({"data": {"repository": {"pullRequest": pull}}})


def _answers(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    """pr's polls read these answers in order, with no wait between them."""
    queue = list(answers)
    monkeypatch.setattr(pr, "_graphql", lambda *fields: queue.pop(0))
    monkeypatch.setattr(pr, "poll_delay", lambda: 0.0)


def test_a_removal_is_confirmed_on_a_second_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub drops the queue entry just before a queued merge lands, so one poll is no removal."""
    _answers(monkeypatch, _poll("OPEN", queued=False), _poll("MERGED", queued=False, merged=True))
    landed = pr.await_queued_merge(244)
    assert landed.oid == MERGED, landed


def test_a_confirmed_removal_names_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A removal confirmed on a second poll is refused naming the reason GitHub recorded."""
    removed = _poll("OPEN", queued=False, reason="FAILED_CHECKS")
    _answers(monkeypatch, removed, removed)
    with pytest.raises(SystemExit, match="FAILED_CHECKS"):
        pr.await_queued_merge(244)


QUEUE_REF = "gh-readonly-queue/develop/pr-1-" + "c" * 40


class _QueueReads:
    """gh_read's answers for one queue ref and a count of runs on its commit (D.518)."""

    def __init__(self, runs: int) -> None:
        self.runs = runs

    def __call__(self, *args: str) -> str:
        joined = " ".join(args)
        if "matching-refs" in joined:
            sha = "d" * 40
            return '[{"ref": "refs/heads/' + QUEUE_REF + '", "object": {"sha": "' + sha + '"}}]'
        if "actions/runs" in joined:
            return '{"total_count": ' + str(self.runs) + ', "workflow_runs": []}'
        raise AssertionError(joined)


def test_a_queued_entry_without_a_run_is_dispatched(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.518: no run on the queue's ref after the grace: dispatched from the base, once."""
    dispatched: list[tuple[str, ...]] = []

    def record(*args: str, check: bool = True) -> str:
        dispatched.append(args)
        return ""

    monkeypatch.setattr(pr, "gh_read", _QueueReads(0))
    monkeypatch.setattr(pr, "gh", record)
    monkeypatch.setattr(pr, "poll_delay", lambda: 0.0)
    assert pr.dispatch_queue_gate(1, "develop", grace=0.0)
    queued = ("workflow", "run", "ci.yml", "--ref", "develop", "-f", "head=" + "d" * 40)
    assert dispatched == [queued], dispatched


def test_a_queued_entry_with_a_run_is_not_dispatched_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D.518: a run already on the queue's ref is the gate, so nothing is dispatched."""
    dispatched: list[tuple[str, ...]] = []

    def record(*args: str, check: bool = True) -> str:
        dispatched.append(args)
        return ""

    monkeypatch.setattr(pr, "gh_read", _QueueReads(1))
    monkeypatch.setattr(pr, "gh", record)
    monkeypatch.setattr(pr, "poll_delay", lambda: 0.0)
    assert not pr.dispatch_queue_gate(1, "develop", grace=0.0)
    assert dispatched == [], dispatched


def test_a_requeued_pull_request_starts_its_count_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """Out of the queue, back in it, out again, then merged: no two unqueued polls in a row."""
    out, back = _poll("OPEN", queued=False), _poll("OPEN", queued=True)
    _answers(monkeypatch, out, back, out, _poll("MERGED", queued=False, merged=True))
    assert pr.await_queued_merge(244).oid == MERGED
