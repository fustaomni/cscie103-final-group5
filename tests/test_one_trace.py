# tests/test_one_trace.py
"""One trace runs from the gateway to every child it starts (D.190).

The gateway injects a W3C TRACEPARENT into a copy of each child's environment, as OpenTelemetry's
environment-carrier specification describes: a fresh trace takes the run id as its trace id, and
an inherited TRACEPARENT is continued, never replaced. A stand-in task prints what it inherited.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from nix_observability import parse_traceparent
from run_ledger import RunRecord
from run_task import main
from spine import Decision

PRINT_TRACE = """
import json
import os

print(json.dumps({"traceparent": os.environ.get("TRACEPARENT")}))
"""
INHERITED = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def _proceed() -> Decision:
    """The toolchain and identity verdicts, injected: these proofs judge the trace, not the copy.

    mutation:check runs each killer in a copy of the tree with a scrubbed environment, where
    neither the toolchain nor the repository identity can be observed (as in the hub's D.729).
    """
    return Decision.model_validate(
        {
            "contract": "decision/v1",
            "action": "proceed",
            "reason_code": "ALL_RULES_PASS",
            "verdict_digest": "0" * 64,
        }
    )


@pytest.fixture(autouse=True)
def _the_stand_in_is_declared(monkeypatch: pytest.MonkeyPatch) -> None:
    """The proofs run a stand-in task, so the gateway is told it is declared (D.108)."""
    import run_task

    monkeypatch.setattr(run_task, "declared_tasks", lambda: frozenset({"trace"}))


def _child_saw(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[str | None, str | None, RunRecord]:
    script = tmp_path / "print_trace.py"
    script.write_text(PRINT_TRACE, encoding="utf-8")
    ledger = tmp_path / "ledger.jsonl"
    code = main(
        ["trace"],
        ledger=ledger,
        launcher=(sys.executable, str(script)),
        identity=_proceed,
        toolchain=_proceed,
    )
    assert code == 0
    printed = [line for line in capsys.readouterr().out.splitlines() if "traceparent" in line]
    trace_id, span_id = parse_traceparent(json.loads(printed[0])["traceparent"])
    record = RunRecord.model_validate_json(ledger.read_text(encoding="utf-8").splitlines()[-1])
    return trace_id, span_id, record


def test_every_child_inherits_the_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.190: with no trace inherited, the run id is the trace id every child carries."""
    monkeypatch.delenv("TRACEPARENT", raising=False)
    trace_id, span_id, record = _child_saw(tmp_path, capsys)
    assert trace_id == record.run_id, (trace_id, record.run_id)
    assert span_id is not None, span_id


def test_an_inherited_traceparent_is_continued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.190: a run started inside a trace joins it, under the same trace id with its own span."""
    monkeypatch.setenv("TRACEPARENT", INHERITED)
    trace_id, span_id, _ = _child_saw(tmp_path, capsys)
    assert trace_id == "4bf92f3577b34da6a3ce929d0e0e4736", trace_id
    assert span_id not in (None, "00f067aa0ba902b7"), span_id
