# tests/test_ing_002_run.py
"""A file is validated before it is admitted, where the run executes (B.48, ING-002 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import admission_validation_run
from admission_validation import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = admission_validation_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_002_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.48: the committed validation holds; a failure that skips the file stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"on_failure": "SKIPPED"})
    monkeypatch.setattr(admission_validation_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "any failure rejects the file with per-column counts" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_admission_validation_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.48: a validation declaration the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(admission_validation_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
