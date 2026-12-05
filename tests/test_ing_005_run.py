# tests/test_ing_005_run.py
"""Bronze stays append-only and refuses rescued data where the run executes (B.62, ING-005 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced, which names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import bronze_contract_run
from bronze_contract import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = bronze_contract_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_005_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.62: the committed contract holds; a bronze that accepts UPDATE stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"append_only": False})
    monkeypatch.setattr(bronze_contract_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "bronze accepts UPDATE and DELETE: delta.appendOnly is not true" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_bronze_contract_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.62: a bronze contract the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(bronze_contract_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
