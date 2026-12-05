# tests/test_sec_004_run.py
"""The regional positive and negative matrix is proven where the run executes (D.33, SEC-004 RUN).

THE RUN'S OWN ENTRY POINT IS DRIVEN: each proof calls main() and reads both its exit code and the
reason it announced, so a refusal names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import regional_matrix_run
from regional_matrix import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = regional_matrix_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_sec_004_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.33: the run holds on the committed matrix and is refused once a case loses its rows."""
    code, said = _ran(capsys)
    assert code == 0, said
    observed = observe(ROOT)
    emptied = observed.cases[0].model_copy(update={"expected_rows": ""})
    broken = observed.model_copy(update={"cases": (emptied, *observed.cases[1:])})
    monkeypatch.setattr(regional_matrix_run, "observe", lambda _root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "but no expected rows" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_regional_matrix_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """D.33: a matrix the run cannot read is refused, never passed."""

    def _fails(_root: Path) -> None:
        raise failure

    monkeypatch.setattr(regional_matrix_run, "observe", _fails)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
