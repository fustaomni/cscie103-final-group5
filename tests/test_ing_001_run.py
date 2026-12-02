# tests/test_ing_001_run.py
"""Every Enefit file is identified by its content where the run executes (B.47, ING-001 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() and reads both its exit code,
which stops the run, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import file_identity_run
from file_identity import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = file_identity_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_001_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.47: the committed identity holds; one that overwrites or loads aliases stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    loosened = observe(ROOT).model_copy(update={"allow_overwrites": True, "alias_expected_rows": 1})
    monkeypatch.setattr(file_identity_run, "observe", lambda root: loosened)
    code, said = _ran(capsys)
    assert code != 0, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_file_identity_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.47: an identity the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(file_identity_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
