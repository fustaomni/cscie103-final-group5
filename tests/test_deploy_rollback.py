# tests/test_deploy_rollback.py
"""deploy:rollback: a gated release tag on main is redeployed through deploy.yml (F.160).

These proofs replace gh, the workflow reader and the clock with scripts of their answers, so
nothing here reaches GitHub. The last reads the committed deploy.yml: it still runs only on
main in production, and its deploy job refuses a release that is not a gated tag on main.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml

import spine
from deploy_rollback import ENTRYPOINT, POLICY, RollbackRequest, main

ROOT = Path(__file__).resolve().parent.parent
RELEASE = "v1"
COMMIT = "c" * 40
RUN_ID = 21
WORKFLOW = ".github/workflows/deploy.yml"
DISPATCH = [
    "api",
    "-X",
    "POST",
    "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches",
    "-f",
    "ref=main",
    "-f",
    f"inputs[release]={RELEASE}",
    "-f",
    f"inputs[commit]={COMMIT}",
    "-F",
    "return_run_details=true",
]
DISPATCHABLE = ("workflow_dispatch",)
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
GATE_FAILED = {**GATE_PASSED, "id": 3, "conclusion": "failure"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": "m" * 40, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}


class FakeGh:
    """gh as deploy_rollback calls it: the tag's commit, main's comparison, the gate, the run."""

    def __init__(
        self,
        *,
        compared: str = "ahead",
        checks: Sequence[Mapping[str, object]] = (GATE_PASSED,),
        runs: Sequence[Mapping[str, object]] = (RUNNING, SUCCEEDED),
    ) -> None:
        self.calls: list[list[str]] = []
        self.compared = compared
        self.checks = checks
        self.runs = list(runs)

    def dispatches(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["api", "-X", "POST"]]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN_ID})
        if "/commits/refs/tags/" in args[-1]:
            return 0, json.dumps({"sha": COMMIT})
        if "/compare/" in args[-1]:
            return 0, json.dumps({"status": self.compared})
        if args[-1].endswith("/check-runs"):
            return 0, json.dumps({"check_runs": list(self.checks)})
        if args[-1].endswith("/status"):
            return 0, json.dumps({"statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 1, ""


def _run(gh: FakeGh, release: str = RELEASE) -> int:
    return main([release], gh=gh, triggers=lambda: DISPATCHABLE, sleep=lambda _: None)


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_rollback_runs_the_daily_job_on_the_release(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.232: a rollback named with a job dispatches deploy.yml to run it on the release."""
    gh = FakeGh()
    ran = main(
        [RELEASE, "prosumers_daily"],
        gh=gh,
        triggers=lambda: DISPATCHABLE,
        sleep=lambda _: None,
        logged=lambda _gh, _made: 7,
    )
    assert ran == 0
    printed = _printed(capsys)
    assert printed["code"] == "rolled_back", printed
    named = [*DISPATCH[:-2], "-f", "inputs[job]=prosumers_daily", *DISPATCH[-2:]]
    assert gh.dispatches() == [named], gh.calls


def test_the_previous_release_tag_is_dispatched_and_followed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A gated release tag main contains is dispatched on main and done only once it succeeds."""
    gh = FakeGh()
    assert _run(gh) == 0
    printed = _printed(capsys)
    assert printed["code"] == "rolled_back", printed
    assert gh.dispatches() == [DISPATCH], gh.calls


def test_a_ref_that_is_not_a_release_tag_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A branch or any other name is never redeployed as a release."""
    gh = FakeGh()
    assert _run(gh, release="main") == 2
    assert "ERR_DEPLOY_ROLLBACK_NOT_RELEASE_TAG" in str(_printed(capsys)["message"])
    assert gh.dispatches() == [], gh.calls


def test_a_tag_main_does_not_contain_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A tag whose commit is not on main is refused before anything is dispatched."""
    gh = FakeGh(compared="diverged")
    assert _run(gh) == 2
    assert "ERR_DEPLOY_ROLLBACK_NOT_ON_MAIN" in str(_printed(capsys)["message"])
    assert gh.dispatches() == [], gh.calls


def test_a_release_the_gate_did_not_pass_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A release whose commit failed the quality gate is never redeployed."""
    gh = FakeGh(checks=(GATE_PASSED, GATE_FAILED))
    assert _run(gh) == 2
    assert "ERR_DEPLOY_ROLLBACK_GATE_NOT_PASSED" in str(_printed(capsys)["message"])
    assert gh.dispatches() == [], gh.calls


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = RollbackRequest(
        release=RELEASE,
        commit=COMMIT,
        contained=True,
        workflow=WORKFLOW,
        triggers=DISPATCHABLE,
        gate="success",
    )
    found = spine.evaluate(request, "not_deploy_rollback", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_DEPLOY_ROLLBACK_INPUT_MISSING" in codes, found


def test_the_deploy_job_checks_a_release_before_it_deploys_it() -> None:
    """deploy.yml takes release, commit and job (F.189); its deploy job confirms the tag first."""
    workflow = yaml.safe_load((ROOT / WORKFLOW).read_text(encoding="utf-8"))
    inputs = workflow[True]["workflow_dispatch"]["inputs"]
    # F.228: unbind names the schemas and volumes bundle:unbind forgets before the deploy.
    # F.232: inject names the failure point a job:dispatch run carries to its inject_failure.
    # F.255: target and through dispatch a staging replay; prod stays the default target.
    expected = {
        "release",
        "commit",
        "job",
        "inject",
        "unbind",
        "compose",
        "runs",
        "repair",
        "target",
        "through",
    }
    assert set(inputs) == expected, inputs
    steps = [step.get("name", "") for step in workflow["jobs"]["deploy"]["steps"]]
    check = steps.index("confirm a rollback release is a gated release tag on main")
    assert check < steps.index("deploy the prod target"), steps
