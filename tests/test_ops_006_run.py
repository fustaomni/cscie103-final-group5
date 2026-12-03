# tests/test_ops_006_run.py
"""OPS-006 is proven where the run executes (F.65).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point and reads both its exit
code, which stops the run, and the reason it announced, so a refusal is shown to come from the
OPS-006 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import dr_reconstruction_run
from dr_reconstruction import judge, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = dr_reconstruction_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ops_006_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.65: the committed record holds; a rebuild into production stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    committed = observe(ROOT)
    broken = committed.model_copy(update={"rebuilt_into": committed.production})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    monkeypatch.setattr(dr_reconstruction_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert why in said, (why, said)


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_reconstruction_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.65: a reconstruction record the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(dr_reconstruction_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
