# tests/test_ci_mirror.py
"""A dispatched gate posts its own verdict to the head as the check the pull request counts (D.513).

GitHub counts no workflow_dispatch check toward a pull request's rollup or a ruleset's required
check. These proofs read the committed gate workflow through the model ci:dispatch reads it
with, and assert the mirror that carries the gate job's own result to the head commit.
"""

from __future__ import annotations

from ci_dispatch import _GateWorkflow, _read_gate


def _gate() -> _GateWorkflow:
    gate = _read_gate()
    assert gate is not None
    return gate


def test_a_dispatched_gate_posts_its_verdict_to_the_head() -> None:
    """The mirror needs the gate, and posts its result as quality gate on the dispatched commit."""
    mirror = _gate().jobs["mirror"]
    assert mirror.needs == "check", mirror.needs
    step = mirror.steps[-1]
    assert "check-runs" in step.run, step.run
    assert 'name="quality gate"' in step.run, step.run
    assert step.env["SHA"] == "${{ github.sha }}", step.env
    assert step.env["VERDICT"] == "${{ needs.check.result }}", step.env


def test_the_verdict_is_posted_only_for_a_dispatch() -> None:
    """Only a dispatched run posts; a run from a pull request event is counted by GitHub itself."""
    condition = _gate().jobs["mirror"].if_
    assert condition == "always() && github.event_name == 'workflow_dispatch'", condition


def test_only_the_mirror_job_may_write_checks() -> None:
    """The gate keeps the workflow's read-only token; the check grant is the mirror's alone."""
    gate = _gate()
    # THE PROPERTY, NOT ONE REPOSITORY'S LIST (D.513): each project declares its own read grants
    # (the hub adds pull-requests for D.380), so the workflow token is pinned to read-only and
    # never to checks; the exact set lives in contracts/workflow-permissions.toml alone.
    granted = gate.permissions
    assert granted is not None, "the gate workflow declares no workflow-level permissions"
    assert set(granted.values()) == {"read"}, granted
    assert "checks" not in granted, granted
    assert gate.jobs["check"].permissions is None, gate.jobs["check"].permissions
    mirror = gate.jobs["mirror"]
    assert mirror.permissions == {"checks": "write"}, mirror.permissions
