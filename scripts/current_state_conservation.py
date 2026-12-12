# scripts/current_state_conservation.py
"""Enforce SLV-008's pair: current-state conservation (B.31).

The declaration names how every source_record_id is accounted for: distinct ids equal the sum
over dispositions, each id holds exactly one disposition, quarantined records count, aggregates
reconcile through contributing ids rather than raw row counts, and the check runs per payload
with zero tolerance. A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "current_state_conservation"
POLICY = ROOT / "policies" / "runs" / "current_state_conservation"
ENTRYPOINT = "data.runs.current_state_conservation.deny"
DECLARATION = "contracts/current-state-conservation.toml"
COMMAND = "current-state-conservation:gate"


class CurrentStateConservation(Contract):
    """The committed declaration of how every source_record_id is conserved."""

    CONTRACT_ID: ClassVar[str] = "current-state-conservation/v1"
    contract: Literal["current-state-conservation/v1"]
    identities: str = Field(min_length=1)
    dispositions_per_id: str = Field(min_length=1)
    aggregates: str = Field(min_length=1)
    quarantined: str = Field(min_length=1)
    checked: str = Field(min_length=1)
    tolerance: str = Field(min_length=1)


def observe(root: Path = ROOT) -> CurrentStateConservation:
    """Read the declaration, validated at the boundary."""
    return from_document(
        CurrentStateConservation,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: CurrentStateConservation) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CurrentStateConservation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "conservation_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed conservation declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "conservation_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every id holds one disposition, sums conserved per payload, zero tolerance"
    return enforce(announce(COMMAND, decision, "conservation_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
