# scripts/grader_handoff.py
"""Enforce REL-002: the grader evidence handoff has a shared and a restricted level (F.42).

The declaration fixes the handoff (timeline, page 15): evidence has two levels; the shared level
lives in repo docs/evidence/ with no login and holds only allowlisted rows and salted
commitments; the restricted level holds each user's per-county result in a Volume folder
readable only by that user's group, with the salt; no per-county value enters the repo; each
export lists generated_by, executed_as, classification and readers, backup-reviewed; a teammate
who did not write the evaluator traces the identities, publication, rules and verification path
from the shared level alone; the security-hold trace shows PUBLISHED and SECURITY_HOLD, never
VERIFIED; and a batch outcome is six separate fields, never one SUCCESS. A change that loosens
any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "grader_handoff"
POLICY = ROOT / "policies" / "runs" / "grader_handoff"
ENTRYPOINT = "data.runs.grader_handoff.deny"
DECLARATION = "contracts/grader-handoff.toml"
COMMAND = "grader-handoff:gate"


class GraderHandoff(Contract):
    """The committed declaration of the grader evidence handoff."""

    CONTRACT_ID: ClassVar[str] = "grader-handoff/v1"
    contract: Literal["grader-handoff/v1"]
    levels: str = Field(min_length=1)
    shared_location: str = Field(min_length=1)
    shared_contents: str = Field(min_length=1)
    restricted_level: str = Field(min_length=1)
    county_values: str = Field(min_length=1)
    export_listing: str = Field(min_length=1)
    independent_trace: str = Field(min_length=1)
    hold_trace: str = Field(min_length=1)
    batch_outcome: str = Field(min_length=1)


def observe(root: Path = ROOT) -> GraderHandoff:
    """Read the declaration, validated at the boundary."""
    return from_document(
        GraderHandoff,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: GraderHandoff) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GraderHandoff, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "handoff_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed handoff declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "handoff_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the grader handoff keeps a shared and a restricted level, county values restricted"
    return enforce(announce(COMMAND, decision, "handoff_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
