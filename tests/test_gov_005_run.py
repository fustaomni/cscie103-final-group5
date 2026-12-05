# tests/test_gov_005_run.py
"""GOV-005 is proven where the run executes (F.53).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point and reads both its exit
code, which stops the run, and the reason it announced, so a refusal is shown to come from the
GOV-005 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import rubric_acceptance_run
from rubric_acceptance import judge, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = rubric_acceptance_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_gov_005_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.53: the committed states hold; a run with no declared states stops."""
    code, said = _ran(capsys)
    assert code == 0, said
    held = observe(ROOT)
    broken = held.model_copy(update={"declared": held.declared.model_copy(update={"states": ()})})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    monkeypatch.setattr(rubric_acceptance_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert why in said, (why, said)


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_rubric_states_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.53: rubric states the run cannot read are refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(rubric_acceptance_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
