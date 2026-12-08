# scripts/recovery_objectives.py
"""Enforce OPS-008's pair: recovery meets its RPO and RTO, step by step (F.39).

RPO is at most one daily batch of data lost, a 24 h gap; RTO is 4 h from an empty namespace to
the dashboard opening with data. Every rebuild step is declared and timed separately, and a step
skipped or reused from the old workspace labels the result PARTIAL RECOVERY, never full-system.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "recovery_objectives"
POLICY = ROOT / "policies" / "runs" / "recovery_objectives"
ENTRYPOINT = "data.runs.recovery_objectives.deny"
OBJECTIVES = "contracts/recovery-objectives.toml"
COMMAND = "recovery-objectives:gate"


class RecoveryObjectives(Contract):
    """The committed recovery objectives and the steps a full recovery rebuilds."""

    CONTRACT_ID: ClassVar[str] = "recovery-objectives/v1"
    contract: Literal["recovery-objectives/v1"]
    rpo_hours: int = Field(strict=True, ge=1)
    rto_hours: int = Field(strict=True, ge=1)
    steps: list[str] = Field(min_length=1)
    timed_separately: bool = Field(strict=True)
    partial_label: str = Field(min_length=1)


class RecoveryObjectivesCheck(Contract):
    """The objectives, as the policy reads them."""

    rpo_hours: int
    rto_hours: int
    steps: list[str]
    timed_separately: bool
    partial_label: str


def observe(root: Path = ROOT) -> RecoveryObjectivesCheck:
    """Read the objectives, validated at the boundary."""
    declared = from_document(
        RecoveryObjectives, tomllib.loads((root / OBJECTIVES).read_text(encoding="utf-8"))
    )
    return RecoveryObjectivesCheck(
        rpo_hours=declared.rpo_hours,
        rto_hours=declared.rto_hours,
        steps=declared.steps,
        timed_separately=declared.timed_separately,
        partial_label=declared.partial_label,
    )


def judge(observed: RecoveryObjectivesCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecoveryObjectivesCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "objectives_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the recovery objectives, refusing objectives that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{OBJECTIVES} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "objectives_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "recovery meets its RPO and RTO with every step declared and timed"
    return enforce(announce(COMMAND, decision, "objectives_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
