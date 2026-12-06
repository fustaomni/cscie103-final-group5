# tests/test_ci_mirror_dispatch.py
"""A dispatched gate's verdict is posted by the base branch's own mirror, for the head (D.712).

GitHub counts no check from a workflow_dispatch run toward a pull request, so the mirror posts
the gate's verdict as the quality gate commit status. Dispatched on a feature branch, the run
would execute that branch's ci.yml, which can edit the mirror into posting success. So the gate
is dispatched from the base with the head as an input, and the base's mirror posts success only
from develop or main. These proofs read the committed gate workflow through ci:dispatch's model.
"""

from __future__ import annotations

from pathlib import Path

from ci_dispatch import WORKFLOW, _GateWorkflow, _read_gate

ROOT = Path(__file__).resolve().parent.parent

# SUCCESS ONLY FOR A SUCCESSFUL GATE RUN FROM THE BASE (D.712): any other run posts failure.
BASE_ONLY = (
    "${{ needs.check.result == 'success'"
    " && (github.ref == 'refs/heads/develop' || github.ref == 'refs/heads/main')"
    " && 'success' || 'failure' }}"
)
GUARD = '[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] &&'


def _gate() -> _GateWorkflow:
    gate = _read_gate()
    assert gate is not None
    return gate


def test_a_dispatch_running_the_base_workflow_posts_the_gate_verdict() -> None:
    """The base's mirror needs the gate and posts quality gate as a status on the head."""
    mirror = _gate().jobs["mirror"]
    assert mirror.needs == "check", mirror.needs
    step = mirror.steps[-1]
    assert 'statuses/$SHA"' in step.run, step.run
    assert "check-runs" not in step.run, step.run
    assert 'context="quality gate"' in step.run, step.run
    assert 'state="$STATE"' in step.run, step.run
    assert step.env["SHA"] == "${{ inputs.head }}", step.env


def test_a_dispatch_whose_workflow_differs_from_the_base_posts_no_success() -> None:
    """Only a successful gate run from develop or main posts success; any other ref, failure."""
    step = _gate().jobs["mirror"].steps[-1]
    assert step.env["STATE"] == BASE_ONLY, step.env


def test_the_dispatch_names_the_head_it_gates() -> None:
    """head is required, checked out, keys the concurrency group and is checked before posting."""
    gate = _gate()
    assert isinstance(gate.on, dict), gate.on
    dispatch = gate.on["workflow_dispatch"]
    assert isinstance(dispatch, dict), dispatch
    inputs = dispatch["inputs"]
    assert isinstance(inputs, dict), inputs
    head = inputs["head"]
    assert isinstance(head, dict), head
    assert head.get("required") is True and head.get("type") == "string", head
    checkout = gate.jobs["check"].steps[0]
    assert checkout.with_.get("ref") == "${{ inputs.head || github.sha }}", checkout.with_
    post = gate.jobs["mirror"].steps[-1]
    assert post.run.startswith(GUARD), post.run
    text = (ROOT / WORKFLOW).read_text(encoding="utf-8")
    assert "-${{ github.ref }}-${{ inputs.head }}" in text, "concurrency is not keyed by head"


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
