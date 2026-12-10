# tests/test_code_scanning_alerts.py
"""F.196: code-scanning:alerts names the open code scanning alerts that block a pull request.

THE TASK ITSELF IS DRIVEN: each proof calls main() with gh faked as GitHub answers, and reads both
its exit code and the reason it announced. Only gh is faked, as prs:status's tests do.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

import code_scanning_alerts

PATH = ".github/workflows/readme-refresh.yml"


def _alert(number: int, severity: str, security: str | None) -> dict[str, object]:
    return {
        "number": number,
        "state": "open",
        "rule": {
            "id": "actions/example-rule",
            "severity": severity,
            "security_severity_level": security,
            "description": "An example finding",
        },
        "tool": {"name": "CodeQL"},
        "most_recent_instance": {
            "ref": "refs/pull/480/merge",
            "location": {"path": PATH, "start_line": 41},
        },
    }


def _gh(answer: str, code: int = 0) -> tuple[Callable[[list[str]], tuple[int, str]], list[str]]:
    asked: list[str] = []

    def gh(args: list[str]) -> tuple[int, str]:
        asked.extend(args)
        return code, answer

    return gh, asked


def _ran(
    gh: Callable[[list[str]], tuple[int, str]], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = code_scanning_alerts.main(["480"], gh=gh)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_an_open_error_alert_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.196: an error-severity alert on the merge ref is refused by tool, rule, file and line."""
    gh, asked = _gh(json.dumps([[_alert(7, "error", None)]]))
    code, said = _ran(gh, capsys)
    assert code != 0, said
    named = f"CodeQL alert 7 (actions/example-rule, error) is open at {PATH}:41"
    assert named in said, said
    assert any("ref=refs/pull/480/merge" in one for one in asked), asked


def test_a_high_security_alert_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """F.196: a warning whose security severity is high blocks as merge protection does."""
    gh, _ = _gh(json.dumps([[_alert(9, "warning", "high")]]))
    code, said = _ran(gh, capsys)
    assert code != 0, said
    assert "CodeQL alert 9 (actions/example-rule, warning)" in said, said


def test_a_pull_request_with_only_notes_passes(capsys: pytest.CaptureFixture[str]) -> None:
    """F.196: notes and low-severity alerts are reported, and nothing is refused for them."""
    gh, _ = _gh(json.dumps([[_alert(3, "note", "low")], []]))
    code, said = _ran(gh, capsys)
    assert code == 0, said


def test_an_unreadable_answer_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.196: an answer gh could not give is refused, never read as no alerts."""
    gh, _ = _gh("", code=1)
    code, said = _ran(gh, capsys)
    assert code != 0, said
    assert "code scanning alerts on pull request 480" in said, said
