# scripts/idempotency.py
"""A second run changes nothing (F.25, INT-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the run records of two
consecutive runs over the same inputs. idempotency/v1 validates them; runs.idempotency refuses a
second run that alters a business table's row count or content hash.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "idempotency"
POLICY = ROOT / "policies" / "runs" / "idempotency"
ENTRYPOINT = "data.runs.idempotency.deny"


class TableState(Contract):
    """One business table as a run left it: its row count and its content hash."""

    table: str
    row_count: int
    content_hash: str


class RunRecord(Contract):
    """One run's record of every business table it wrote."""

    run_id: str
    tables: tuple[TableState, ...]


class Idempotency(Contract):
    """idempotency/v1: two consecutive runs over the same inputs."""

    CONTRACT_ID: ClassVar[str] = "idempotency/v1"
    contract: Literal["idempotency/v1"] = "idempotency/v1"
    first: RunRecord
    second: RunRecord


def judge(observed: Idempotency) -> tuple[Decision, str]:
    """runs.idempotency's decision over the two runs."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
