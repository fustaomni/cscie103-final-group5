# tests/test_rel_005_run.py
"""REL-005 is proven where the run executes (F.73).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point and reads both its exit
code, which stops the run, and the reason it announced, so a refusal is shown to come from the
REL-005 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import course_submission_run
from course_submission import judge, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = course_submission_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_rel_005_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.73: the committed declaration holds; a run where only some members present stops."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"presenters": "SOME_LIVE"})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    monkeypatch.setattr(course_submission_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert why in said, (why, said)


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_declaration_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.73: a submission declaration the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(course_submission_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
