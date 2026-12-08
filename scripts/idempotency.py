# scripts/idempotency.py
"""A second run changes nothing (F.25, INT-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the run records of two
consecutive runs over the same inputs. idempotency/v1 validates them; runs.idempotency refuses a
second run that alters a business table's row count or content hash.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import CommandOutcome, announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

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


# THE GATE (F.106): every committed two-run record is judged before merge. The record file is
# required, so an absent or malformed one is refused; an empty list says no runs exist yet.
RECORDS = "contracts/run-records.toml"
COMMAND = "idempotency:gate"


class RunRecords(Contract):
    """run-records/v1: every committed two-run record, each judged by runs.idempotency."""

    CONTRACT_ID: ClassVar[str] = "run-records/v1"
    contract: Literal["run-records/v1"]
    pairs: tuple[Idempotency, ...]


def observe(root: Path = ROOT) -> RunRecords:
    """The committed run records, validated at the boundary."""
    text = (root / RECORDS).read_text(encoding="utf-8")
    return from_document(RunRecords, tomllib.loads(text))


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunRecords, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "records_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge every committed two-run record, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{RECORDS} cannot be validated: {failure}")
    for pair in observed.pairs:
        decision, why = judge(pair)
        if decision.action != "proceed":
            code = refusal_code(decision, "second_run_changed")
            return enforce(announce(COMMAND, decision, code, why, {}))
    said = f"{len(observed.pairs)} two-run record(s), each second run changed nothing"
    kept = CommandOutcome.model_validate(
        {
            "command": COMMAND,
            "outcome": "success",
            "code": "runs_kept",
            "message": said,
            "data": {},
        }
    )
    print(kept.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
