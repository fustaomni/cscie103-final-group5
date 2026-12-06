# tests/test_ci_mirror.py
"""A dispatched gate posts its verdict to the head as the status the pull request counts (D.515).

GitHub counts no check from a workflow_dispatch run toward a pull request: a check run posted
from it joins that run's check suite. A commit status has no suite, so these proofs read the
committed gate workflow through ci:dispatch's model and assert the status the mirror posts.
"""

from __future__ import annotations

from ci_dispatch import _GateWorkflow, _read_gate


def _gate() -> _GateWorkflow:
    gate = _read_gate()
    assert gate is not None
    return gate


# SUCCESS ONLY WHEN THE GATE SUCCEEDED (D.515): a failed, cancelled or skipped gate posts failure.
SUCCESS_ONLY = "${{ needs.check.result == 'success' && 'success' || 'failure' }}"


def test_a_dispatched_gate_posts_its_verdict_as_a_commit_status() -> None:
    """The mirror needs the gate, and posts quality gate as a status on the dispatched commit."""
    mirror = _gate().jobs["mirror"]
    assert mirror.needs == "check", mirror.needs
    step = mirror.steps[-1]
    assert 'statuses/$SHA"' in step.run, step.run
    assert "check-runs" not in step.run, step.run
    assert 'context="quality gate"' in step.run, step.run
    # THE DISPATCHED HEAD, OR THE RUN'S OWN COMMIT WHEN NONE IS NAMED (F.134).
    assert step.env["SHA"] == "${{ inputs.head || github.sha }}", step.env


def test_only_a_successful_gate_posts_success() -> None:
    """A failed, cancelled or skipped gate posts failure; only a successful gate posts success."""
    step = _gate().jobs["mirror"].steps[-1]
    assert step.env["STATE"] == SUCCESS_ONLY, step.env
    assert 'state="$STATE"' in step.run, step.run


def test_the_verdict_is_posted_only_for_a_dispatch() -> None:
    """Only a dispatched run posts; a run from a pull request event is counted by GitHub itself."""
    condition = _gate().jobs["mirror"].if_
    assert condition == "always() && github.event_name == 'workflow_dispatch'", condition


def test_only_the_mirror_job_may_write_statuses() -> None:
    """The gate keeps the workflow's read-only token; the status grant is the mirror's alone."""
    gate = _gate()
    # THE PROPERTY, NOT ONE REPOSITORY'S LIST (D.513): each project declares its own read grants
    # (the hub adds pull-requests for D.380), so the workflow token is pinned to read-only and
    # never to checks or statuses; the exact set lives in contracts/workflow-permissions.toml.
    granted = gate.permissions
    assert granted is not None, "the gate workflow declares no workflow-level permissions"
    assert set(granted.values()) == {"read"}, granted
    assert not {"checks", "statuses"} & granted.keys(), granted
    assert gate.jobs["check"].permissions is None, gate.jobs["check"].permissions
    mirror = gate.jobs["mirror"]
    assert mirror.permissions == {"statuses": "write"}, mirror.permissions
