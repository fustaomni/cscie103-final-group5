# tests/test_idempotency.py
"""A second run changes nothing (F.25, INT-002).

REAL OPA JUDGES EVERY PROOF: idempotency/v1 validates the observation and runs.idempotency
decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import idempotency
from idempotency import Idempotency, RunRecord, TableState

FACT = TableState(table="gold.fact_energy_hourly", row_count=1000, content_hash="sha256:aa")


def _judged(second: TableState) -> tuple[str, str]:
    first = RunRecord(run_id="run-1", tables=(FACT,))
    again = RunRecord(run_id="run-2", tables=(second,))
    decision, said = idempotency.judge(Idempotency(first=first, second=again))
    return decision.action, said


def test_a_second_run_that_changes_nothing_proceeds() -> None:
    """F.25: the passing case, so each refusal below is the rule biting."""
    action, said = _judged(FACT)
    assert action == "proceed", said


def test_a_second_run_that_changes_a_row_count_is_refused() -> None:
    """F.25: a second run over the same inputs that adds a row is refused."""
    action, said = _judged(FACT.model_copy(update={"row_count": 1001}))
    assert action != "proceed"
    assert "1001 rows after the second run" in said


def test_a_second_run_that_changes_a_content_hash_is_refused() -> None:
    """F.25: a second run that rewrites a table's content is refused."""
    action, said = _judged(FACT.model_copy(update={"content_hash": "sha256:bb"}))
    assert action != "proceed"
    assert "sha256:bb" in said
