# tests/test_ops_005_run.py
"""OPS-005 is proven where the run executes (F.62).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point and reads both its exit
code, which stops the run, and the reason it announced, so a refusal is shown to come from the
OPS-005 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import benchmark_correctness_run
from benchmark_correctness import judge, observe

ROOT = Path(__file__).resolve().parent.parent


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = benchmark_correctness_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ops_005_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.62: the committed protocol holds; timing with the result cache on stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    broken = observe(ROOT).model_copy(update={"result_cache": "ON"})
    decision, why = judge(broken)
    assert decision.action != "proceed", why
    monkeypatch.setattr(benchmark_correctness_run, "observe", lambda root: broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert why in said, (why, said)


@pytest.mark.parametrize("failure", [OSError("gone"), ValueError("bad"), KeyError("absent")])
def test_a_run_whose_protocol_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.62: a benchmark protocol the run cannot read is refused, never passed."""

    def unreadable(root: Path) -> object:
        raise failure

    monkeypatch.setattr(benchmark_correctness_run, "observe", unreadable)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "cannot be read" in said, said
