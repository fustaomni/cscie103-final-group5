# tests/test_ing_006_run.py
"""The candidate listing is frozen once per run, where the run executes (B.60, ING-006 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import candidate_listing_run
from candidate_listing import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = candidate_listing_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_006_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.60: the committed listing holds; a migration that edits a decision stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"migration": "EDIT_DECISION"})
    monkeypatch.setattr(candidate_listing_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "a migration adds a revalidation row and never edits a decision" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_candidate_listing_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.60: a candidate listing the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(candidate_listing_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
