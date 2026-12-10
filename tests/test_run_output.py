# tests/test_run_output.py
"""run:output: a failed job run's error is read from each failed task's own run (F.191).

These proofs replace the two Databricks readers with scripts of their answers, so nothing here
reaches Databricks.
"""

from __future__ import annotations

import json

import pytest

import spine
from run_output import ENTRYPOINT, POLICY, JobRun, OutputRequest, TaskOutput, main

JOB_RUN = 297716433981130
TASK_RUN = 455644833
FAILED_RUN = {
    "run_id": JOB_RUN,
    "state": {"life_cycle_state": "TERMINATED", "result_state": "FAILED"},
    "tasks": [
        {
            "task_key": "admit_files",
            "run_id": TASK_RUN,
            "state": {"life_cycle_state": "TERMINATED", "result_state": "FAILED"},
        },
        {
            "task_key": "ingest_silver",
            "run_id": TASK_RUN + 1,
            "state": {"life_cycle_state": "SKIPPED", "result_state": "UPSTREAM_FAILED"},
        },
    ],
}
ERROR = "FileNotFoundError: /Volumes/c/s/raw/landing/client"
TRACE = "Traceback (most recent call last)"


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_failed_task_reports_the_error_of_its_own_task_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The failed task's output is asked of its own run id; a skipped task is not reported."""
    asked: list[int] = []

    def output(run_id: int) -> TaskOutput:
        asked.append(run_id)
        return TaskOutput(error=ERROR, error_trace=TRACE)

    run = JobRun.model_validate(FAILED_RUN)
    assert main([str(JOB_RUN)], get_run=lambda _id: run, get_output=output) == 0
    printed = _printed(capsys)
    assert printed["code"] == "output_read", printed
    assert asked == [TASK_RUN], asked
    data = printed["data"]
    assert isinstance(data, dict), printed
    failed = data["failed"]
    assert isinstance(failed, list), data
    assert [task["task_key"] for task in failed] == ["admit_files"], failed
    assert failed[0]["error"] == ERROR, failed
    assert failed[0]["error_trace"] == TRACE, failed


def test_a_run_that_cannot_be_read_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A run Databricks did not serve is refused, never reported as nothing wrong."""
    assert main([str(JOB_RUN)], get_run=lambda _id: None, get_output=lambda _id: None) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_RUN_OUTPUT_UNREAD" in message, message


def test_a_failed_task_whose_output_cannot_be_read_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A failed task whose own output was not served is refused, never reported clean."""
    run = JobRun.model_validate(FAILED_RUN)
    assert main([str(JOB_RUN)], get_run=lambda _id: run, get_output=lambda _id: None) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_RUN_OUTPUT_TASK_UNREAD" in message, message


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = OutputRequest(run_id=JOB_RUN, run=None, failed=())
    found = spine.evaluate(request, "not_run_output", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_RUN_OUTPUT_INPUT_MISSING" in codes, found
