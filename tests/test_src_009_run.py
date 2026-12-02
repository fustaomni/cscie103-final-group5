# tests/test_src_009_run.py
"""The time identity holds where the run executes (C.21, SRC-009 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on the committed declaration
and a zone database that answers as the run's machine would, and reads both its exit
code, which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import time_identity
import time_identity_run

ROOT = Path(__file__).resolve().parents[1]


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = time_identity_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_src_009_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.21: the committed days hold here; a zone database that miscounts them stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    monkeypatch.setattr(time_identity, "_hours", lambda day: 24)
    code, said = _ran(capsys)
    assert code != 0, said


@pytest.mark.parametrize("failure", [OSError("unreadable"), KeyError("Europe/Tallinn")])
def test_a_run_whose_time_identity_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """C.21: an unreadable declaration or a missing zone is refused; never passed."""

    def broken(root: Path) -> time_identity.TimeIdentityCheck:
        raise failure

    monkeypatch.setattr(time_identity_run, "observe", broken)
    code, said = _ran(capsys)
    assert code != 0, said
