# tests/test_slv_004_run.py
"""Seven incremental streams are proven where the run executes (B.64, SLV-004 RUN).

THE RUN'S OWN ENTRY POINT IS DRIVEN: each proof calls main() and reads both its exit code and the
reason it announced, so a refusal names the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import incremental_streams_run
from incremental_streams import observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = incremental_streams_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_slv_004_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.64: the run holds on the committed declaration and is refused once a source drops."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"streams": 6})
    monkeypatch.setattr(incremental_streams_run, "observe", lambda _root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "all seven Enefit sources must stream incrementally" in said, said


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_incremental_streams_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.64: a declaration the run cannot read is refused, never passed."""

    def _fails(_root: Path) -> None:
        raise failure

    monkeypatch.setattr(incremental_streams_run, "observe", _fails)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
