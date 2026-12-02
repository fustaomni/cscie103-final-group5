# tests/test_ing_003_run.py
"""Numbered materialization is proven where the run executes (B.49, ING-003 RUN).

THE RUN'S OWN ENTRY POINT IS DRIVEN: each proof calls main() and reads both its exit code and the
reason it announced, so a refusal names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import numbered_materialization_run
from numbered_materialization import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = numbered_materialization_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ing_003_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.49: the run holds on the committed declaration and is refused once it overwrites."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"allow_overwrites": True})
    monkeypatch.setattr(numbered_materialization_run, "observe", lambda _root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "a monitored file is never overwritten" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_numbered_materialization_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.49: a declaration the run cannot read is refused, never passed."""

    def _fails(_root: Path) -> None:
        raise failure

    monkeypatch.setattr(numbered_materialization_run, "observe", _fails)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
