# tests/test_job_runs.py
"""job:runs lists a deployed job's runs newest first, read-only (F.284)."""

from __future__ import annotations

import json

import pytest

from command_outcome import CommandOutcome
from databricks_cli import Jobs
from job_runs import ListedRuns, RunsRequest, main


def _jobs(*names: str) -> Jobs:
    return Jobs.model_validate(
        [{"job_id": 10 + at, "settings": {"name": name}} for at, name in enumerate(names)]
    )


def _runs() -> ListedRuns:
    return ListedRuns.model_validate(
        [
            {
                "run_id": 1,
                "start_time": 100,
                "trigger": "ONE_TIME",
                "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
            },
            {
                "run_id": 2,
                "start_time": 300,
                "trigger": "PERIODIC",
                "state": {"life_cycle_state": "RUNNING"},
            },
        ]
    )


def _printed(capsys: pytest.CaptureFixture[str]) -> CommandOutcome:
    return CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_jobs_runs_are_listed_newest_first_with_their_trigger(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.284: the one job whose name ends with the name asked for, its runs newest first."""
    asked: list[int] = []

    def runs(job_id: int) -> ListedRuns:
        asked.append(job_id)
        return _runs()

    def jobs() -> Jobs:
        return _jobs("other", "[dev someone] prosumers-daily_gh")

    code = main(["daily_gh"], list_jobs=jobs, list_runs=runs)
    printed = _printed(capsys)
    assert code == 0, printed
    assert printed.code == "runs_listed", printed
    assert asked == [11], printed
    listed = RunsRequest.model_validate_json(json.dumps(printed.data)).runs or ()
    assert [one.run_id for one in listed] == [2, 1], printed
    assert [one.trigger for one in listed] == ["PERIODIC", "ONE_TIME"], printed


def test_a_name_no_single_job_matches_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.284: several jobs or none ending with the name is refused, and no runs are read."""
    asked: list[int] = []

    def runs(job_id: int) -> ListedRuns:
        asked.append(job_id)
        return _runs()

    def two() -> Jobs:
        return _jobs("a_daily_gh", "b_daily_gh")

    code = main(["daily_gh"], list_jobs=two, list_runs=runs)
    printed = _printed(capsys)
    assert code != 0, printed
    assert "ERR_JOB_RUNS_AMBIGUOUS" in printed.message, printed
    assert asked == [], printed

    def one() -> Jobs:
        return _jobs("a_daily_gh")

    code = main(["nothing_here"], list_jobs=one, list_runs=runs)
    printed = _printed(capsys)
    assert code != 0, printed
    assert "ERR_JOB_RUNS_NO_JOB" in printed.message, printed
    assert asked == [], printed


def test_a_listing_that_cannot_be_read_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.284: an unread job list or run list is refused, never reported as no runs."""

    def unread_jobs() -> Jobs | None:
        return None

    def unread_runs(job_id: int) -> ListedRuns | None:
        return None

    def one() -> Jobs:
        return _jobs("prosumers-daily_gh")

    code = main(["daily_gh"], list_jobs=unread_jobs, list_runs=unread_runs)
    assert code != 0
    assert "ERR_JOB_RUNS_UNLISTED" in _printed(capsys).message
    code = main(["daily_gh"], list_jobs=one, list_runs=unread_runs)
    assert code != 0
    assert "ERR_JOB_RUNS_UNREAD" in _printed(capsys).message
