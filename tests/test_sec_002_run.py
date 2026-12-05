# tests/test_sec_002_run.py
"""The county row filter is proven where the run executes (D.32, SEC-002 RUN).

THE RUN'S OWN ENTRY POINT IS DRIVEN: each proof calls main() and reads both its exit code and the
reason it announced, so a refusal names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import row_filter_run
from row_filter import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = row_filter_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_sec_002_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.32: the run holds on the committed filter and is refused once it filters another column."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"column": "region"})
    monkeypatch.setattr(row_filter_run, "observe", lambda _root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "is filtered on region, not county" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_row_filter_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """D.32: a filter the run cannot read is refused, never passed."""

    def _fails(_root: Path) -> None:
        raise failure

    monkeypatch.setattr(row_filter_run, "observe", _fails)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
