# tests/test_ing_010_run.py
"""Every source keeps its approval lifecycle where the run executes (B.59, ING-010 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_lifecycle_run
from source_lifecycle import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_lifecycle_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_010_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.59: the committed lifecycle holds; sources without approvals stop the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    loosened = observe(ROOT).model_copy(update={"approvals": [], "refusal": ""})
    monkeypatch.setattr(source_lifecycle_run, "observe", lambda root: loosened)
    code, said = _ran(capsys)
    assert code != 0, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_source_lifecycle_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.59: a lifecycle the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(source_lifecycle_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
