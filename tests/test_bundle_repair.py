# tests/test_bundle_repair.py
"""bundle:repair: a failed prod run of the daily job is repaired in place (F.162).

These proofs replace the Databricks CLI with scripted answers, so nothing here reaches a
workspace.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

import spine
from bundle_repair import ENTRYPOINT, JOB, POLICY, JobRun, RepairRequest, RunState, main

RUN_ID = 8801


def _run(result: str | None, name: str = JOB) -> JobRun:
    state = RunState(life_cycle_state="TERMINATED", result_state=result)
    return JobRun(run_id=RUN_ID, run_name=name, state=state)


def _answers(*runs: JobRun | None) -> Callable[[int], JobRun | None]:
    queue = list(runs)

    def get(run_id: int) -> JobRun | None:
        assert run_id == RUN_ID
        return queue.pop(0)

    return get


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_failed_run_is_repaired_to_success(capsys: pytest.CaptureFixture[str]) -> None:
    """A failed run of the prod daily job is repaired once and read again as SUCCESS."""
    repaired: list[int] = []
    get = _answers(_run("FAILED"), _run("SUCCESS"))
    assert main([str(RUN_ID)], get=get, repair=repaired.append) == 0
    assert _printed(capsys)["code"] == "repaired"
    assert repaired == [RUN_ID]


def test_a_run_that_did_not_fail_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A run that succeeded has nothing to repair, and no repair is sent."""
    repaired: list[int] = []
    assert main([str(RUN_ID)], get=_answers(_run("SUCCESS")), repair=repaired.append) == 2
    assert "ERR_BUNDLE_REPAIR_NOT_FAILED" in str(_printed(capsys)["message"])
    assert repaired == []


def test_a_run_of_another_job_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A dev run carries a prefixed name, so it is never repaired as the prod daily job."""
    repaired: list[int] = []
    dev = _run("FAILED", name="[dev someone] prosumers-daily")
    assert main([str(RUN_ID)], get=_answers(dev), repair=repaired.append) == 2
    assert "ERR_BUNDLE_REPAIR_OTHER_JOB" in str(_printed(capsys)["message"])
    assert repaired == []


def test_an_unread_run_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A run the CLI could not read is never repaired blind."""
    repaired: list[int] = []
    assert main([str(RUN_ID)], get=_answers(None), repair=repaired.append) == 2
    assert "ERR_BUNDLE_REPAIR_UNOBSERVED" in str(_printed(capsys)["message"])
    assert repaired == []


def test_a_repair_that_does_not_end_in_success_is_halted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A repair that leaves the run failed is reported with the state it ended in."""
    get = _answers(_run("FAILED"), _run("FAILED"))
    assert main([str(RUN_ID)], get=get, repair=lambda _: None) == 1
    printed = _printed(capsys)
    assert printed["code"] == "repair_failed", printed
    assert "TERMINATED/FAILED" in str(printed["message"]), printed


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = RepairRequest(run_id=RUN_ID, job="prosumers-daily", run=None)
    found = spine.evaluate(request, "not_bundle_repair", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_BUNDLE_REPAIR_INPUT_MISSING" in codes, found


def _ended(life: str, result: str | None) -> JobRun:
    state = RunState(life_cycle_state=life, result_state=result)
    return JobRun(run_id=RUN_ID, run_name=JOB, state=state)


def test_a_run_databricks_ended_internal_error_failed_is_repaired(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.243: a task's failure ends the job run INTERNAL_ERROR/FAILED, and that run is repaired."""
    repaired: list[int] = []
    get = _answers(_ended("INTERNAL_ERROR", "FAILED"), _run("SUCCESS"))
    assert main([str(RUN_ID)], get=get, repair=repaired.append) == 0
    assert _printed(capsys)["code"] == "repaired"
    assert repaired == [RUN_ID]


def test_a_run_still_terminating_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.243: a run not yet ended is never repaired, whatever result it is heading for."""
    repaired: list[int] = []
    get = _answers(_ended("TERMINATING", "FAILED"))
    assert main([str(RUN_ID)], get=get, repair=repaired.append) == 2
    assert "ERR_BUNDLE_REPAIR_NOT_FAILED" in str(_printed(capsys)["message"])
    assert repaired == []
