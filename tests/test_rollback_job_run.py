# tests/test_rollback_job_run.py
"""A rollback names the job run it started, read from its own workflow run's log (F.257).

deploy:rollback dispatched deploy.yml with a job and followed the workflow to success, but
named no Databricks run (workflow runs 50829299837 and 50832897970), so the F.9 release record
could not cite them. These proofs script gh's answers, so nothing reaches GitHub or Databricks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest

import run_logs
from deploy_rollback import main

RELEASE = "v1"
COMMIT = "c" * 40
RUN_ID = 21
JOB = "prosumers_daily"
DATABRICKS_RUN = 455644833
WORKFLOW = ".github/workflows/deploy.yml"
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": "m" * 40, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
PAGE = f"Run URL: https://example.cloud.databricks.com/jobs/77/runs/{DATABRICKS_RUN}"


class FakeGh:
    """gh as deploy_rollback calls it, including the dispatched workflow run's own log."""

    def __init__(self, log: str) -> None:
        self.calls: list[list[str]] = []
        self.log = log
        self.runs: list[Mapping[str, object]] = [RUNNING, SUCCEEDED]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args == ["run", "view", str(RUN_ID), "--log"]:
            return 0, self.log
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN_ID})
        if "/commits/refs/tags/" in args[-1]:
            return 0, json.dumps({"sha": COMMIT})
        if "/compare/" in args[-1]:
            return 0, json.dumps({"status": "ahead"})
        if args[-1].endswith("/check-runs"):
            return 0, json.dumps({"check_runs": [GATE_PASSED]})
        if args[-1].endswith("/status"):
            return 0, json.dumps({"statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 1, ""


def _rollback(gh: FakeGh, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, object]]:
    code = main(
        [RELEASE, JOB],
        gh=gh,
        triggers=lambda: ("workflow_dispatch",),
        sleep=lambda _: None,
    )
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return code, printed


def test_a_rollback_names_the_job_run_its_workflow_logged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The run page deploy.yml's log names is reported as databricks_run."""
    code, printed = _rollback(FakeGh(PAGE), capsys)
    assert code == 0, printed
    assert printed["code"] == "rolled_back", printed
    data = printed["data"]
    assert isinstance(data, dict)
    assert data["databricks_run"] == DATABRICKS_RUN, data


def test_a_rollback_whose_log_names_no_run_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A job rollback whose log names no run stops and says so, never a bare success."""
    code, printed = _rollback(FakeGh("no run page here"), capsys)
    assert code != 0, printed
    assert printed["code"] == "rollback_run_unnamed", printed
    data = printed["data"]
    assert isinstance(data, dict)
    assert data["databricks_run"] is None, data


def test_a_finished_workflow_run_resolves_its_job_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """run:logs names the job run a passed deploy.yml run logged, so past runs can be cited."""
    view = {"status": "completed", "conclusion": "success", "headSha": "m", "url": "u"}

    def gh(args: list[str]) -> tuple[int, str]:
        if args == ["run", "view", str(RUN_ID), "--log"]:
            return 0, PAGE
        return 0, json.dumps({**view, "jobs": []})

    code = run_logs.main([str(RUN_ID)], gh=gh)
    printed = json.loads(capsys.readouterr().out)
    assert code == 0, printed
    assert printed["code"] == "run_passed", printed
    assert printed["data"]["databricks_run"] == DATABRICKS_RUN, printed
