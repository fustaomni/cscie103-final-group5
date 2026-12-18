# tests/test_job_dispatch.py
"""job:dispatch: a prod job runs through deploy.yml after main deploys, its run named (F.189).

These proofs replace gh, the job resolver, the Databricks reader and the clock with scripts of
their answers, so nothing here reaches GitHub or Databricks; the last reads deploy.yml itself.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
import yaml

import bundle
import job_dispatch
import spine
from ci_dispatch import _GateWorkflow
from job_dispatch import ENTRYPOINT, POLICY, JobRequest, _JobRuns, _Jobs, _read, main
from run_output import FailedTask

ROOT = Path(__file__).resolve().parent.parent
HEAD = "e" * 40
RUN_ID = 12
DATABRICKS_RUN = 455644833
JOB = "prosumers_daily"
DEPLOYED = "prosumers-daily"
WORKFLOW = ".github/workflows/deploy.yml"
DISPATCH = [
    "api",
    "-X",
    "POST",
    "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches",
    "-f",
    "ref=main",
    "-f",
    f"inputs[job]={JOB}",
    "-F",
    "return_run_details=true",
]
DISPATCHABLE = ("workflow_dispatch",)
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
GATE_FAILED = {**GATE_PASSED, "id": 3, "conclusion": "failure"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": HEAD, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
FAILED = {**RUNNING, "status": "completed", "conclusion": "failure"}
ADMIT_FAILED = FailedTask(
    task_key="admit_files",
    run_id=DATABRICKS_RUN + 1,
    result_state="FAILED",
    state_message="Workload failed, see run output for details",
    error="FileNotFoundError: landing",
    error_trace="Traceback",
)


class FakeGh:
    """gh as job_dispatch calls it: main's head, the gate, the dispatch and the run it made."""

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


def _run(gh: FakeGh, *, deployed: str | None = DEPLOYED, ran: int | None = DATABRICKS_RUN) -> int:
    return main(
        [JOB],
        gh=gh,
        resolve=lambda _job: deployed,
        read=lambda _name, _since: ran,
        output=lambda _ran: (ADMIT_FAILED,),
        sleep=lambda _: None,
    )


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_job_runs_after_main_deploys_and_its_databricks_run_is_named(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The gate passed: deploy.yml is dispatched with the job, followed, and its run is named."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    assert _run(gh) == 0
    printed = _printed(capsys)
    assert printed["code"] == "job_ran", printed
    assert gh.dispatches() == [DISPATCH], gh.calls
    data = printed["data"]
    assert isinstance(data, dict), printed
    assert data["databricks_run"] == DATABRICKS_RUN, data


def test_a_job_prod_does_not_deploy_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A job the prod target does not deploy is never dispatched."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, deployed=None) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_JOB_DISPATCH_JOB_UNDECLARED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_head_the_gate_did_not_pass_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A failed quality gate on main's head is never deployed, so its job never runs."""
    gh = FakeGh([GATE_PASSED, GATE_FAILED], [SUCCEEDED])
    assert _run(gh) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_JOB_DISPATCH_GATE_NOT_PASSED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_failed_workflow_run_is_reported_failed(capsys: pytest.CaptureFixture[str]) -> None:
    """A workflow run that completes without success is the job failing, never the job run."""
    gh = FakeGh([GATE_PASSED], [RUNNING, FAILED])
    assert _run(gh) == 1
    printed = _printed(capsys)
    assert printed["code"] == "job_failed", printed


def test_a_failed_job_names_its_run_and_each_failed_tasks_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A workflow that fails after its job started still names the run and its failed task."""
    gh = FakeGh([GATE_PASSED], [RUNNING, FAILED])
    assert _run(gh) == 1
    printed = _printed(capsys)
    assert printed["code"] == "job_failed", printed
    assert "admit_files" in str(printed["message"]), printed
    data = printed["data"]
    assert isinstance(data, dict), printed
    assert data["databricks_run"] == DATABRICKS_RUN, data
    assert data["failed_tasks"] == [ADMIT_FAILED.model_dump(mode="json")], data


def test_a_run_databricks_does_not_show_is_reported_unfound(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A workflow that succeeded with no Databricks run to name leaves nothing to record."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, ran=None) == 1
    printed = _printed(capsys)
    assert printed["code"] == "run_unfound", printed


def _answering(listed: list[dict[str, int]]) -> Callable[..., object]:
    """The CLI boundary as _read calls it: one job by its name, then that job's runs."""

    def cli(_model: object, *args: str, **_kwargs: object) -> object:
        if args[:2] == ("jobs", "list"):
            return _Jobs.model_validate([{"job_id": 7}])
        return _JobRuns.model_validate(listed)

    return cli


def test_only_a_run_started_since_the_dispatch_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The latest run started since the dispatch is named; a run from before it never is."""
    older, newer = {"run_id": 1, "start_time": 100}, {"run_id": 2, "start_time": 5_000}
    monkeypatch.setattr(job_dispatch, "cli", _answering([older, newer]))
    assert _read(DEPLOYED, 1_000) == 2
    monkeypatch.setattr(job_dispatch, "cli", _answering([older]))
    assert _read(DEPLOYED, 1_000) is None


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = JobRequest(
        job=JOB,
        deployed=DEPLOYED,
        ref="main",
        head=HEAD,
        workflow=WORKFLOW,
        triggers=DISPATCHABLE,
        gate="success",
    )
    found = spine.evaluate(request, "not_job_dispatch", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_JOB_DISPATCH_INPUT_MISSING" in codes, found


def test_the_deploy_workflow_runs_the_named_job_after_deploying() -> None:
    """deploy.yml takes a job, and its deploy step runs that job on prod once main deploys."""
    text = (ROOT / WORKFLOW).read_text(encoding="utf-8")
    workflow = _GateWorkflow.model_validate(yaml.safe_load(text))
    runs = [step.run for step in workflow.jobs["deploy"].steps if step.run]
    deployed = [run for run in runs if "mise run run bundle:deploy prod" in run]
    assert any('mise run run bundle:run "$JOB" prod' in run for run in deployed), runs
    assert "JOB: ${{ inputs.job }}" in text, text


POINTS = ("silver:before", "silver:after")


def _inject(gh: FakeGh, point: str) -> int:
    return main(
        [JOB, point],
        gh=gh,
        resolve=lambda _job: DEPLOYED,
        read=lambda _name, _since: DATABRICKS_RUN,
        output=lambda _ran: (),
        sleep=lambda _: None,
        points=lambda: POINTS,
    )


def test_a_declared_failure_point_is_passed_to_the_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.232: a point retry-recovery declares is dispatched as deploy.yml's inject input."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    assert _inject(gh, "silver:before") == 0, _printed(capsys)
    injected = [*DISPATCH[:-2], "-f", "inputs[inject]=silver:before", *DISPATCH[-2:]]
    assert gh.dispatches() == [injected], gh.calls


def test_an_undeclared_failure_point_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.232: a point retry-recovery does not declare is refused before anything is dispatched."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _inject(gh, "silver:during") == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_JOB_DISPATCH_INJECT_UNDECLARED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_every_declared_point_is_read_from_the_recovery_contract() -> None:
    """F.232: the points are each write before and after, as contracts/retry-recovery.toml lists."""
    points = job_dispatch._points()
    assert points is not None
    assert "bronze:before" in points, points
    assert "run_record:after" in points, points


def test_the_run_takes_the_injected_point_as_its_job_parameter() -> None:
    """F.232: bundle:run passes the point to databricks bundle run as inject_failure."""
    (injected,) = bundle.commands("run", "prod", JOB, inject="silver:before")
    assert injected[-2:] == ("--", "--inject_failure=silver:before"), injected
    (plain,) = bundle.commands("run", "prod", JOB)
    assert "--" not in plain, plain


def test_the_deploy_workflow_passes_the_injected_point_to_the_run() -> None:
    """F.232: deploy.yml takes the point and hands it to bundle:run after the job."""
    text = (ROOT / WORKFLOW).read_text(encoding="utf-8")
    assert "INJECT: ${{ inputs.inject }}" in text, text
    assert 'bundle:run "$JOB" prod ${INJECT:+"$INJECT"}' in text, text
