# scripts/violation_quarantine.py
"""Enforce SLV-002's pair: idempotent violation quarantine (B.26).

The declaration names how a violation row is keyed and written, in which order the quarantine
and silver MERGEs run, what makes a replay change nothing, and what happens to a file that
bypasses admission (timeline, page 18). A change that loosens any of these is refused before
it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "violation_quarantine"
POLICY = ROOT / "policies" / "runs" / "violation_quarantine"
ENTRYPOINT = "data.runs.violation_quarantine.deny"
DECLARATION = "contracts/violation-quarantine.toml"
COMMAND = "violation-quarantine:gate"


class ViolationQuarantine(Contract):
    """The committed declaration of how a violation is quarantined, once and by key."""

    CONTRACT_ID: ClassVar[str] = "violation-quarantine/v1"
    contract: Literal["violation-quarantine/v1"]
    violation_key: list[str] = Field(min_length=1)
    quarantine_write: str = Field(min_length=1)
    order: list[str] = Field(min_length=1)
    silver_key: str = Field(min_length=1)
    replay: str = Field(min_length=1)
    idempotency_from: str = Field(min_length=1)
    partitions: str = Field(min_length=1)
    admission_bypass: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ViolationQuarantine:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ViolationQuarantine,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ViolationQuarantine) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ViolationQuarantine, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "quarantine_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed violation-quarantine declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "quarantine_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one keyed violation row per record and rule, and a replay changes nothing"
    return enforce(announce(COMMAND, decision, "quarantine_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
