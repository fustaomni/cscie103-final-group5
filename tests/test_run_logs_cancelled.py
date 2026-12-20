# tests/test_run_logs_cancelled.py
"""F.223: run:logs names a cancelled run as cancelled, never as a failed step.

A merge queue eviction cancelled #546's queue run 49178401677 before any gate leg ran, and the
gate aggregator logged RESULT: cancelled. Read as failed steps, a cancellation sends a reader to
fix tests that never ran. Each proof drives main() with gh faked as GitHub answers.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence

import pytest

import run_logs

Gh = Callable[[list[str]], tuple[int, str]]
FAILED_LOG = "deploy prod\tdeploy the prod target\t2026-12-10T12:50:00.0000000Z Error: boom\n"


def _view(conclusion: str, jobs: Sequence[Mapping[str, object]]) -> str:
    run = {"status": "completed", "conclusion": conclusion, "headSha": "b16c902", "url": "u"}
    return json.dumps({**run, "jobs": jobs})


def _gh(view: str, log: str = "") -> Gh:
    def gh(args: list[str]) -> tuple[int, str]:
        return 0, (log if "--log-failed" in args else view)

    return gh


def _ran(gh: Gh, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = run_logs.main(["49178401677"], gh=gh)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_cancelled_run_is_named_cancelled_not_failed(capsys: pytest.CaptureFixture[str]) -> None:
    """F.223: a cancelled run is refused as cancelled; its cancelled step is no failed step."""
    step = {"name": "run the gate leg", "conclusion": "cancelled"}
    job = {"name": "gates (gate 1)", "conclusion": "cancelled", "steps": [step]}
    code, said = _ran(_gh(_view("cancelled", [job])), capsys)
    assert code != 0, said
    assert "run 49178401677 was cancelled before it finished" in said, said
    assert "gates (gate 1) / run the gate leg: cancelled" not in said, said


def test_the_jobs_that_never_ran_are_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.223: every job the cancellation stopped is named, with or without steps."""
    jobs = [
        {"name": "gates (spark 1)", "conclusion": "cancelled", "steps": []},
        {"name": "quality gate", "conclusion": "skipped", "steps": []},
    ]
    code, said = _ran(_gh(_view("cancelled", jobs)), capsys)
    assert code != 0, said
    assert "jobs that never ran: gates (spark 1), quality gate" in said, said


def test_a_failed_run_is_still_read_as_failed(capsys: pytest.CaptureFixture[str]) -> None:
    """F.223: a run that failed is still refused by its failed step, never as cancelled."""
    step = {"name": "deploy the prod target", "conclusion": "failure"}
    job = {"name": "deploy prod", "conclusion": "failure", "steps": [step]}
    code, said = _ran(_gh(_view("failure", [job]), FAILED_LOG), capsys)
    assert code != 0, said
    assert "deploy prod / deploy the prod target: failure" in said, said
    assert "was cancelled" not in said, said
