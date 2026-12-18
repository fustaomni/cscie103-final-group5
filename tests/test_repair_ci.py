# tests/test_repair_ci.py
"""repair:ci: a failed prod run is repaired as the CI principal in deploy.yml (F.244).

These proofs replace gh and the clock with scripts of their answers, so nothing here reaches
GitHub or Databricks; the last proof reads the committed deploy.yml itself.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

import spine
from evidence_ci import SKIPPED_ON_COMPOSE
from repair_ci import ENTRYPOINT, POLICY, RepairCiRequest, _dispatch, _repairs, main

ROOT = Path(__file__).resolve().parent.parent
HEAD = "e" * 40
RUN_ID = 34
REPAIRED = 600
WORKFLOW = ".github/workflows/deploy.yml"
DISPATCH = [
    "api",
    "-X",
    "POST",
    "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches",
    "-f",
    "ref=main",
    "-f",
    f"inputs[repair]={REPAIRED}",
    "-f",
    f"inputs[runs]={REPAIRED}",
    "-F",
    "return_run_details=true",
]
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
GATE_FAILED = {**GATE_PASSED, "id": 3, "conclusion": "failure"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": HEAD, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
FAILED = {**RUNNING, "status": "completed", "conclusion": "failure"}


class FakeGh:
    """gh as repair_ci calls it: main's head, the gate, the dispatch and the run it made."""

    def __init__(
        self,
        checks: Sequence[Mapping[str, object]],
        runs: Sequence[Mapping[str, object]],
    ) -> None:
        self.calls: list[list[str]] = []
        self.checks = checks
        self.runs = list(runs)

    def dispatches(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["api", "-X", "POST"]]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN_ID, "run_url": "u", "html_url": "h"})
        if args[-1].endswith("/commits/main"):
            return 0, json.dumps({"sha": HEAD})
        if args[-1].endswith("/check-runs"):
            payload = {"total_count": len(self.checks), "check_runs": list(self.checks)}
            return 0, json.dumps(payload)
        if args[-1].endswith("/status"):
            return 0, json.dumps({"state": "success", "statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 0, ""


def _run(gh: FakeGh, *, repairs: bool | None = True) -> int:
    return main([str(REPAIRED)], gh=gh, sleep=lambda _: None, repairs=lambda: repairs)


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_failed_run_is_repaired_as_the_ci_principal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.244: deploy.yml is dispatched on main naming the run to repair, and followed to success."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    assert _run(gh) == 0
    printed = _printed(capsys)
    assert printed["code"] == "repaired", printed
    assert gh.dispatches() == [DISPATCH], gh.calls


def test_a_head_the_gate_did_not_pass_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.244: a failed quality gate on main's head repairs nothing."""
    gh = FakeGh([GATE_PASSED, GATE_FAILED], [SUCCEEDED])
    assert _run(gh) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_REPAIR_CI_GATE_NOT_PASSED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_workflow_without_the_repair_step_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.244: a deploy.yml that would not run bundle:repair is never dispatched to repair."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, repairs=False) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_REPAIR_CI_UNDECLARED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_repair_run_that_failed_is_halted(capsys: pytest.CaptureFixture[str]) -> None:
    """F.244: a workflow run that did not succeed is never reported as a repair."""
    gh = FakeGh([GATE_PASSED], [RUNNING, FAILED])
    assert _run(gh) == 1
    assert _printed(capsys)["code"] == "repair_failed"


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = RepairCiRequest(
        run_id=REPAIRED,
        ref="main",
        head=HEAD,
        workflow=WORKFLOW,
        triggers=("workflow_dispatch",),
        gate="success",
        repairs=True,
    )
    found = spine.evaluate(request, "not_repair_ci", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_REPAIR_CI_INPUT_MISSING" in codes, found


def test_the_deploy_workflow_repairs_without_deploying() -> None:
    """F.244: deploy.yml runs bundle:repair on a repair dispatch, which names runs, so the deploy
    step, skipped on any dispatch naming runs (F.236), never redeploys prod."""
    assert _repairs(ROOT) is True
    request = RepairCiRequest(
        run_id=REPAIRED,
        ref="main",
        head=HEAD,
        workflow=WORKFLOW,
        triggers=("workflow_dispatch",),
        gate="success",
        repairs=True,
    )
    assert f"inputs[runs]={REPAIRED}" in _dispatch(request)
    assert "inputs.runs == ''" in SKIPPED_ON_COMPOSE
