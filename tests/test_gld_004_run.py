# tests/test_gld_004_run.py
"""GLD-004 is proven where the run executes (B.72).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point and reads both its exit
code, which stops the run, and the reason it announced, so a refusal is shown to come from the
GLD-004 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import extended_gold_run
from extended_gold import judge, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = extended_gold_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_gld_004_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.72: the committed product holds; one written at a daily grain stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"grain": "COUNTY_X_DAY"})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    monkeypatch.setattr(extended_gold_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert why in said, (why, said)


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_extended_gold_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.72: an extended gold declaration the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(extended_gold_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
