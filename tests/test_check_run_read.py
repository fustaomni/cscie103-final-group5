# tests/test_check_run_read.py
"""F.197: check-run:read names why a pull request's check failed, in the check's own words.

THE TASK ITSELF IS DRIVEN: each proof calls main() with gh faked as GitHub answers, and reads both
its exit code and the reason it announced. Only gh is faked, as prs:status's tests do.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

import check_run_read

HEAD = "a184a9c6d205"
NOTE = {
    "path": ".github/workflows/readme-refresh.yml",
    "start_line": 41,
    "annotation_level": "failure",
    "title": "Example rule",
    "message": "An example finding",
}


def _run(conclusion: str) -> dict[str, object]:
    return {
        "name": "CodeQL",
        "status": "completed",
        "conclusion": conclusion,
        "html_url": "https://example.test/runs/1",
        "output": {"title": "Configuration not found", "summary": "1 configuration not found"},
    }


def _gh(runs: list[dict[str, object]], code: int = 0) -> Callable[[list[str]], tuple[int, str]]:
    def gh(args: list[str]) -> tuple[int, str]:
        if args[1].endswith("/pulls/480"):
            return 0, json.dumps({"head": {"sha": HEAD}})
        if f"/commits/{HEAD}/check-runs?check_name=CodeQL" in args[1]:
            return code, json.dumps({"total_count": len(runs), "check_runs": runs})
        if args[1].endswith("/check-runs/7/annotations"):
            return 0, json.dumps([NOTE])
        return 1, ""

    return gh


def _ran(
    gh: Callable[[list[str]], tuple[int, str]], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = check_run_read.main(["480", "CodeQL"], gh=gh)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_failed_check_is_named_by_its_own_title_and_summary(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.197: a failed run is refused with its title and summary, read from the head commit."""
    code, said = _ran(_gh([_run("failure")]), capsys)
    assert code != 0, said
    named = "CodeQL concluded failure: Configuration not found -- 1 configuration not found"
    assert named in said, said


def test_a_passing_check_passes(capsys: pytest.CaptureFixture[str]) -> None:
    """F.197: a check whose every run succeeded is reported and passes."""
    code, said = _ran(_gh([_run("success")]), capsys)
    assert code == 0, said


def test_a_check_with_no_run_on_the_head_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.197: a check name with no run on the head commit is refused, never read as passing."""
    code, said = _ran(_gh([]), capsys)
    assert code != 0, said
    assert f"no CodeQL check run on pull request 480's head {HEAD}" in said, said


def test_a_failed_checks_annotation_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.198: each line a failed run annotated is refused by path, line, level and message."""
    annotated = {**_run("failure"), "id": 7}
    annotated["output"] = {"title": "1 new alert", "summary": "s", "annotations_count": 1}
    code, said = _ran(_gh([annotated]), capsys)
    assert code != 0, said
    named = "CodeQL annotation at .github/workflows/readme-refresh.yml:41 (failure): Example rule"
    assert named in said, said


def test_an_unreadable_answer_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.197: an answer gh could not give is refused, naming the check and the pull request."""
    code, said = _ran(_gh([], code=1), capsys)
    assert code != 0, said
    assert "CodeQL check runs on pull request 480" in said, said


def test_a_run_still_in_progress_is_refused_not_passed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.240: a run that has not completed is refused as pending, never reported as passed."""
    running = {**_run("success"), "status": "in_progress", "conclusion": None}
    code, said = _ran(_gh([running]), capsys)
    assert code != 0, said
    assert "CodeQL is still in_progress: a run that has not completed has not passed" in said, said


def test_a_completed_run_is_not_held_as_pending(capsys: pytest.CaptureFixture[str]) -> None:
    """F.240: a completed, successful run passes; only an unfinished run is held."""
    code, said = _ran(_gh([_run("success")]), capsys)
    assert code == 0, said
    assert "still" not in said, said
