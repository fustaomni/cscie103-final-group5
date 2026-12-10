# tests/test_run_logs.py
"""F.201: run:logs names why a workflow run read by its id ended.

THE TASK ITSELF IS DRIVEN: each proof calls main() with gh faked as GitHub answers, and reads both
its exit code and the reason it announced. Only gh is faked, as check-run:read's tests do.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

import run_logs

LOG = "deploy prod\tdeploy the prod target\t2026-12-10T12:50:00.0000000Z Error: boom\n"


def _view(conclusion: str) -> str:
    step = {"name": "deploy the prod target", "conclusion": conclusion}
    job = {"name": "deploy prod", "conclusion": conclusion, "steps": [step]}
    run = {"status": "completed", "conclusion": conclusion, "headSha": "b16c902", "url": "u"}
    return json.dumps({**run, "jobs": [job]})


def _gh(view: str, code: int = 0) -> Callable[[list[str]], tuple[int, str]]:
    def gh(args: list[str]) -> tuple[int, str]:
        if "--log-failed" in args:
            return code, LOG
        return code, view

    return gh


def _ran(
    gh: Callable[[list[str]], tuple[int, str]], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = run_logs.main(["7"], gh=gh)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_failed_step_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.201: a failed run is refused by the step that failed and the error line it logged."""
    code, said = _ran(_gh(_view("failure")), capsys)
    assert code != 0, said
    assert "run 7: deploy prod / deploy the prod target: failure" in said, said
    assert "Error: boom" in said, said


def test_a_refusal_code_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.202: a task's own [ERR_<CODE>] refusal inside a failed step is named with its message."""
    refused = 'deploy prod\tpreflight\t2026-12-10T12:51:27.0Z "[ERR_EXAMPLE_REFUSED] why"\n'

    def gh(args: list[str]) -> tuple[int, str]:
        return 0, (refused if "--log-failed" in args else _view("failure"))

    code, said = _ran(gh, capsys)
    assert code != 0, said
    assert "[ERR_EXAMPLE_REFUSED] why" in said, said


def test_a_successful_run_passes(capsys: pytest.CaptureFixture[str]) -> None:
    """F.201: a run that concluded in success is reported, and nothing is refused."""
    code, said = _ran(_gh(_view("success")), capsys)
    assert code == 0, said


def test_an_unreadable_run_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.201: an answer gh could not give is refused, never read as a passing run."""
    code, said = _ran(_gh("", code=1), capsys)
    assert code != 0, said
    assert "run 7 is not readable through gh run view" in said, said
