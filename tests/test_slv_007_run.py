# tests/test_slv_007_run.py
"""Backward-compatible schema migration is proven where the run executes (B.67, SLV-007 RUN).

THE RUN'S OWN ENTRY POINT IS DRIVEN: each proof calls main() and reads both its exit code and the
reason it announced, so a refusal names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import schema_migration_run
from schema_migration import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = schema_migration_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_slv_007_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.67: the run holds on the committed declaration and is refused for a NOT NULL column."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"nullability": "NOT_NULL"})
    monkeypatch.setattr(schema_migration_run, "observe", lambda _root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "an added column must be nullable" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_schema_migration_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.67: a declaration the run cannot read is refused, never passed."""

    def _fails(_root: Path) -> None:
        raise failure

    monkeypatch.setattr(schema_migration_run, "observe", _fails)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
