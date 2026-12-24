# tests/test_evidence_record.py
"""evidence:record: a terminal prod run of the daily job is saved as evidence (F.159).

These proofs replace the Databricks CLI with scripts of its answers and write into a temporary
root, so nothing here reaches a workspace or the committed evidence.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

import spine
from environment_portability import deployed_job
from evidence_record import ENTRYPOINT, JOB, POLICY, RecordRequest, main

RUN_ID = 7701
FINISHED = {
    "run_id": RUN_ID,
    "job_id": 31,
    "run_name": JOB,
    "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS", "state_message": ""},
    "start_time": 1,
    "end_time": 2,
    "run_page_url": "https://example/run/7701",
    "tasks": [
        {
            "task_key": "admit_files",
            "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
        }
    ],
}


def _fake(answer: Mapping[str, object] | None) -> Callable[[int], tuple[int, str]]:
    def get(run_id: int) -> tuple[int, str]:
        assert run_id == RUN_ID
        return (1, "") if answer is None else (0, json.dumps(answer))

    return get


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_a_terminated_run_is_recorded_as_its_evidence(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A finished run of the prod daily job is written to evidence/runs/<run_id>.json."""
    assert main([str(RUN_ID)], get=_fake(FINISHED), root=tmp_path) == 0
    assert _printed(capsys)["code"] == "recorded"
    written = json.loads((tmp_path / "evidence" / "runs" / f"{RUN_ID}.json").read_text())
    assert written["state"]["result_state"] == "SUCCESS", written
    assert [task["task_key"] for task in written["tasks"]] == ["admit_files"], written


def test_a_run_not_yet_terminal_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A run still going is not yet evidence of anything, and nothing is written."""
    running = {**FINISHED, "state": {"life_cycle_state": "RUNNING"}}
    assert main([str(RUN_ID)], get=_fake(running), root=tmp_path) == 2
    assert "ERR_EVIDENCE_RECORD_NOT_TERMINAL" in str(_printed(capsys)["message"])
    assert not (tmp_path / "evidence").exists()


def test_a_run_of_another_job_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A dev run carries a prefixed name, so it is never recorded as prod evidence."""
    dev = {**FINISHED, "run_name": "[dev someone] prosumers-daily"}
    assert main([str(RUN_ID)], get=_fake(dev), root=tmp_path) == 2
    assert "ERR_EVIDENCE_RECORD_OTHER_JOB" in str(_printed(capsys)["message"])
    assert not (tmp_path / "evidence").exists()


def test_an_unread_run_is_refused(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """A run the CLI could not read is never recorded as an empty one."""
    assert main([str(RUN_ID)], get=_fake(None), root=tmp_path) == 2
    assert "ERR_EVIDENCE_RECORD_UNOBSERVED" in str(_printed(capsys)["message"])


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = RecordRequest(run_id=RUN_ID, job="prosumers-daily", run=None)
    found = spine.evaluate(request, "not_evidence_record", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_EVIDENCE_RECORD_INPUT_MISSING" in codes, found


def test_a_run_of_the_staging_job_is_recorded_with_its_target(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """F.264: the staging replay deploys main too, so its run is evidence, named as staging's."""
    staging = deployed_job("prosumers-daily", target="staging")
    assert staging != JOB, "staging must deploy the daily job under its own name"
    assert main([str(RUN_ID)], get=_fake({**FINISHED, "run_name": staging}), root=tmp_path) == 0
    assert _printed(capsys)["code"] == "recorded"
    written = json.loads((tmp_path / "evidence" / "runs" / f"{RUN_ID}.json").read_text())
    assert written["run_name"] == staging, written


def test_a_run_of_a_job_the_bundle_never_deploys_is_still_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """F.264 widens the check to the targets deploying main, never to any job carrying the stem."""
    stray = {**FINISHED, "run_name": "prosumers-daily_qa_gh"}
    assert main([str(RUN_ID)], get=_fake(stray), root=tmp_path) == 2
    assert "ERR_EVIDENCE_RECORD_OTHER_JOB" in str(_printed(capsys)["message"])
    assert not (tmp_path / "evidence").exists()
