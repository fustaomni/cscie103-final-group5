# scripts/record_dispositions.py
"""Enforce SLV-003's pair: deterministic record dispositions (B.27).

The declaration names the dispositions a record can take, the precedence that picks its one
current disposition, which records duplicate and conflict detection compares, which duplicate is
accepted, and how counts are conserved (timeline, page 18, section C). A change that loosens any
of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "record_dispositions"
POLICY = ROOT / "policies" / "runs" / "record_dispositions"
ENTRYPOINT = "data.runs.record_dispositions.deny"
DECLARATION = "contracts/record-dispositions.toml"
COMMAND = "record-dispositions:gate"


class RecordDispositions(Contract):
    """The committed declaration of how each record gets its one current disposition."""

    CONTRACT_ID: ClassVar[str] = "record-dispositions/v1"
    contract: Literal["record-dispositions/v1"]
    dispositions: list[str] = Field(min_length=1)
    precedence: list[str] = Field(min_length=1)
    current: str = Field(min_length=1)
    conflict_scope: str = Field(min_length=1)
    superseded: str = Field(min_length=1)
    duplicate_winner: str = Field(min_length=1)
    conservation: str = Field(min_length=1)
    aggregates: str = Field(min_length=1)
    bronze: str = Field(min_length=1)


def observe(root: Path = ROOT) -> RecordDispositions:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RecordDispositions,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: RecordDispositions) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecordDispositions, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "dispositions_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed record-dispositions declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dispositions_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one current disposition per record by precedence, and every count conserved"
    return enforce(announce(COMMAND, decision, "dispositions_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
