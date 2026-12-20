# tests/test_evidence_record_history.py
"""evidence:record keeps a repaired run's attempts, asking Databricks for them (F.247).

jobs get-run leaves repair_history out unless include_history is asked for, so the repaired run
600542058243633 was recorded with no ORIGINAL attempt and release-candidate refused to compose
(deploy.yml run 50468579347). These proofs replace the CLI boundary with a script of its answer.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

import evidence_record
from evidence_record import RecordedRun, _get

REPAIRED = 600542058243633
HISTORY = [
    {"type": "ORIGINAL", "state": {"life_cycle_state": "INTERNAL_ERROR", "result_state": "FAILED"}},
    {"type": "REPAIR", "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"}},
]


def _answering(asked: list[tuple[str, ...]]) -> Callable[..., RecordedRun]:
    def cli(model: type[RecordedRun], *args: str) -> RecordedRun:
        asked.append(args)
        history = HISTORY if "--include-history" in args else []
        return model.model_validate(
            {
                "run_id": REPAIRED,
                "job_id": 7,
                "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
                "repair_history": history,
            }
        )

    return cli


def test_the_run_is_read_with_its_repair_history(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.247: jobs get-run is asked for the repair history, which it omits by default."""
    asked: list[tuple[str, ...]] = []
    monkeypatch.setattr(evidence_record, "cli", _answering(asked))
    code, _ = _get(REPAIRED)
    assert code == 0
    assert asked == [("jobs", "get-run", str(REPAIRED), "--include-history", "-o", "json")]


def test_a_repaired_run_keeps_its_original_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.247: the record of a repaired run names the failed ORIGINAL attempt compose reads."""
    monkeypatch.setattr(evidence_record, "cli", _answering([]))
    code, out = _get(REPAIRED)
    assert code == 0
    recorded = RecordedRun.model_validate_json(out)
    original = next(one for one in recorded.repair_history if one.type == "ORIGINAL")
    assert original.state is not None
    assert original.state.result_state == "FAILED"
