# tests/test_deploy_dispatch.py
"""deploy:dispatch: prod is deployed through deploy.yml on main, followed to its end (F.161).

F.1, F.6, F.8 and F.9 each need a bundle-deployed prod run, and deploy.yml is workflow_dispatch
only. These proofs replace gh, the workflow reader and the clock with scripts of their answers,
so nothing here reaches GitHub; the first reads the committed deploy workflow itself.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

import pytest

import spine
from deploy_dispatch import ENTRYPOINT, POLICY, DeployRequest, _triggers, main

HEAD = "d" * 40
RUN_ID = 11
WORKFLOW = ".github/workflows/deploy.yml"
DISPATCH = [
    "api",
    "-X",
    "POST",
    "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches",
    "-f",
    "ref=main",
    "-F",
    "return_run_details=true",
]
DISPATCHABLE = ("workflow_dispatch",)
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
GATE_FAILED = {**GATE_PASSED, "id": 3, "conclusion": "failure"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": HEAD, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
FAILED = {**RUNNING, "status": "completed", "conclusion": "failure"}


class FakeGh:
    """gh as deploy_dispatch calls it: main's head, the gate, the dispatch and the run it made."""

    def __init__(
        self,
        checks: Sequence[Mapping[str, object]],
        runs: Sequence[Mapping[str, object]],
        *,
        statuses: Sequence[Mapping[str, object]] = (),
        named: bool = True,
        checks_read: bool = True,
    ) -> None:
        self.calls: list[list[str]] = []
        self.checks = checks
        self.runs = list(runs)
        self.statuses = statuses
        self.named = named
        self.checks_read = checks_read

    def dispatches(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["api", "-X", "POST"]]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args[:3] == ["api", "-X", "POST"]:
            answer = {"workflow_run_id": RUN_ID, "run_url": "u", "html_url": "h"}
            return (0, json.dumps(answer)) if self.named else (0, "")
        if args[-1].endswith("/commits/main"):
            return 0, json.dumps({"sha": HEAD})
        if args[-1].endswith("/check-runs"):
            payload = {"total_count": len(self.checks), "check_runs": list(self.checks)}
            return (0, json.dumps(payload)) if self.checks_read else (1, "")
        if args[-1].endswith("/status"):
            return 0, json.dumps({"state": "success", "statuses": list(self.statuses)})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            if not self.runs:
                return 1, ""
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 0, ""


def _run(gh: FakeGh, triggers: tuple[str, ...] | None = DISPATCHABLE) -> int:
    return main([], gh=gh, triggers=lambda: triggers, sleep=lambda _: None)


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_the_deploy_workflow_can_be_dispatched() -> None:
    """The committed deploy.yml declares workflow_dispatch, read exactly as deploy:dispatch does."""
    triggers = _triggers()
    assert triggers is not None
    assert "workflow_dispatch" in triggers, triggers


def test_main_is_dispatched_and_followed_to_its_conclusion(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The gate passed on main: deploy.yml is dispatched on main and done only once it succeeds."""
    gh = FakeGh([GATE_PASSED], [RUNNING, RUNNING, SUCCEEDED])
    assert _run(gh) == 0
    printed = _printed(capsys)
    assert printed["code"] == "deployed", printed
    assert gh.dispatches() == [DISPATCH], gh.calls


def test_main_dispatches_with_the_keys_to_unbind(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: deploy:dispatch <kind.name>... sends them as deploy.yml's unbind input, once."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    keys = ["schemas.prosumers", "volumes.prosumers_raw"]
    code = main(keys, gh=gh, triggers=lambda: DISPATCHABLE, sleep=lambda _: None)
    printed = _printed(capsys)
    assert code == 0, printed
    unbind = ["-f", "inputs[unbind]=schemas.prosumers volumes.prosumers_raw"]
    assert gh.dispatches() == [[*DISPATCH, *unbind]], gh.calls


def test_a_head_the_gate_did_not_pass_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A failed quality gate on main's head is never deployed."""
    gh = FakeGh([GATE_PASSED, GATE_FAILED], [SUCCEEDED])
    assert _run(gh) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_DEPLOY_DISPATCH_GATE_NOT_PASSED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_failed_gate_status_outweighs_a_passing_check_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The gate's commit status and its check run must both pass when both report it."""
    failed = ({"context": "quality gate", "state": "failure"},)
    gh = FakeGh([GATE_PASSED], [SUCCEEDED], statuses=failed)
    assert _run(gh) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_DEPLOY_DISPATCH_GATE_NOT_PASSED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_an_unread_gate_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A gate that could not be read is never read as passed."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED], checks_read=False)
    assert _run(gh) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_DEPLOY_DISPATCH_UNOBSERVED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_workflow_without_the_dispatch_trigger_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """GitHub refuses to dispatch a workflow without the trigger, so it is refused first."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, triggers=("push",)) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_DEPLOY_DISPATCH_NOT_DISPATCHABLE" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_dispatch_github_names_no_run_for_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """gh accepting a dispatch without naming its run is no deploy that can be followed."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED], named=False)
    assert _run(gh) == 1
    printed = _printed(capsys)
    assert printed["code"] == "dispatch_unnamed", printed
    assert len(gh.dispatches()) == 1, gh.calls


def test_a_deploy_run_that_fails_is_reported_failed(capsys: pytest.CaptureFixture[str]) -> None:
    """A run that completes without success is the deploy failing, never the deploy done."""
    gh = FakeGh([GATE_PASSED], [RUNNING, FAILED])
    assert _run(gh) == 1
    printed = _printed(capsys)
    assert printed["code"] == "deploy_failed", printed


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = DeployRequest(
        ref="main",
        head=HEAD,
        workflow=WORKFLOW,
        triggers=DISPATCHABLE,
        gate="success",
    )
    found = spine.evaluate(request, "not_deploy_dispatch", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_DEPLOY_DISPATCH_INPUT_MISSING" in codes, found
