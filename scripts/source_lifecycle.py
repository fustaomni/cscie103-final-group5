# scripts/source_lifecycle.py
"""Enforce ING-010's pair: every Enefit source moves through its approval lifecycle (B.16).

The declaration names the four states a source moves through, UNPROFILED > PROFILED > APPROVED >
REVOKED, the seven Enefit sources, and the refusal a production task raises without an approval,
SOURCE_NOT_APPROVED. Each source holds exactly one approval record, and a source is APPROVED only
with its committed profile and the SHA-256 of its approved schema: approval is a merged pull
request carrying the profile query, its output and the DDL (timeline, page 6).
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "source_lifecycle"
POLICY = ROOT / "policies" / "runs" / "source_lifecycle"
ENTRYPOINT = "data.runs.source_lifecycle.deny"
LIFECYCLE = "contracts/source-lifecycle.toml"
APPROVALS = "contracts/source-approvals.toml"
COMMAND = "source-lifecycle:gate"


class SourceLifecycle(Contract):
    """The committed declaration of the approval lifecycle every Enefit source moves through."""

    CONTRACT_ID: ClassVar[str] = "source-lifecycle/v1"
    contract: Literal["source-lifecycle/v1"]
    states: list[str] = Field(min_length=1)
    sources: list[str] = Field(min_length=1)
    refusal: str = Field(min_length=1)


class ApprovalSeen(Contract):
    """One source's approval record, as the repository commits it."""

    source: str
    profile: str
    schema_hash: str
    state: Literal["UNPROFILED", "PROFILED", "APPROVED", "REVOKED"]


class SourceLifecycleCheck(Contract):
    """The declaration beside every approval record the repository commits."""

    states: list[str]
    sources: list[str]
    refusal: str
    approvals: list[ApprovalSeen]


class _Approval(Reading):
    source: str
    profile: str
    schema_hash: str
    state: Literal["UNPROFILED", "PROFILED", "APPROVED", "REVOKED"]


class _Approvals(Reading):
    approvals: list[_Approval] = Field(default_factory=list)


def observe(root: Path = ROOT) -> SourceLifecycleCheck:
    """Read the declaration and the approval records, both validated at the boundary."""
    declared = from_document(
        SourceLifecycle, tomllib.loads((root / LIFECYCLE).read_text(encoding="utf-8"))
    )
    committed = from_document(
        _Approvals, tomllib.loads((root / APPROVALS).read_text(encoding="utf-8"))
    )
    return SourceLifecycleCheck(
        states=declared.states,
        sources=declared.sources,
        refusal=declared.refusal,
        approvals=[
            ApprovalSeen(
                source=found.source,
                profile=found.profile,
                schema_hash=found.schema_hash,
                state=found.state,
            )
            for found in committed.approvals
        ],
    )


def judge(observed: SourceLifecycleCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceLifecycleCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "lifecycle_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed lifecycle against the committed approvals, refusing the unreadable."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{LIFECYCLE} or {APPROVALS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "lifecycle_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.sources)} sources follow the approved source lifecycle"
    return enforce(announce(COMMAND, decision, "lifecycle_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
