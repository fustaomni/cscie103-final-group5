# scripts/security_hold.py
"""Enforce SEC-006: a held batch regains access only through the recovery states (D.21).

The declaration fixes the security hold state machine (timeline, page 17): a failed probe
revokes SELECT and records its reason and commit-to-probe window; remediation is a pull request
whose seven cases and regional tests pass on prosumers_ci; re-verification re-grants SELECT to
the two probe principals only; a failed re-verification revokes the probe grants again and keeps
the schedule paused; access is restored only by the bundle's grants and both test users' rerun;
a successful replacement job alone never restores access; and every transition is logged with
its reason, operator and evidence. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "security_hold"
POLICY = ROOT / "policies" / "runs" / "security_hold"
ENTRYPOINT = "data.runs.security_hold.deny"
DECLARATION = "contracts/security-hold.toml"
COMMAND = "security-hold:gate"


class SecurityHold(Contract):
    """The committed declaration of the security hold and its recovery states."""

    CONTRACT_ID: ClassVar[str] = "security-hold/v1"
    contract: Literal["security-hold/v1"]
    hold_entry: str = Field(min_length=1)
    remediation: str = Field(min_length=1)
    reverify_grants: str = Field(min_length=1)
    failed_reverify: str = Field(min_length=1)
    restore: str = Field(min_length=1)
    replacement_job: str = Field(min_length=1)
    transitions: str = Field(min_length=1)


def observe(root: Path = ROOT) -> SecurityHold:
    """Read the declaration, validated at the boundary."""
    return from_document(
        SecurityHold,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: SecurityHold) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SecurityHold, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "hold_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed hold declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "hold_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a held batch regains access only through the logged recovery states"
    return enforce(announce(COMMAND, decision, "hold_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
