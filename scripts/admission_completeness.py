# scripts/admission_completeness.py
"""Enforce ING-008's pair: admission completeness and recovery (B.33).

The declaration names when admit_files lists its candidates and what they are, how payloads
pending recovery and late arrivals are kept apart, what a decision is bound to, what makes a
batch admission-complete, and what happens to one that is not (timeline, page 19). A change that
loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "admission_completeness"
POLICY = ROOT / "policies" / "runs" / "admission_completeness"
ENTRYPOINT = "data.runs.admission_completeness.deny"
DECLARATION = "contracts/admission-completeness.toml"
COMMAND = "admission-completeness:gate"


class AdmissionCompleteness(Contract):
    """The committed declaration of how a run freezes, decides and completes its admission."""

    CONTRACT_ID: ClassVar[str] = "admission-completeness/v1"
    contract: Literal["admission-completeness/v1"]
    listing: str = Field(min_length=1)
    candidates_are: list[str] = Field(min_length=1)
    pending_recovery: str = Field(min_length=1)
    late_arrival: str = Field(min_length=1)
    decision_bound_to: str = Field(min_length=1)
    complete_requires: list[str] = Field(min_length=1)
    incomplete_batch: str = Field(min_length=1)
    forced_publish: str = Field(min_length=1)


def observe(root: Path = ROOT) -> AdmissionCompleteness:
    """Read the declaration, validated at the boundary."""
    return from_document(
        AdmissionCompleteness,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: AdmissionCompleteness) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AdmissionCompleteness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "admission_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed admission-completeness declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "admission_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one frozen listing per run, and an incomplete batch is never published"
    return enforce(announce(COMMAND, decision, "admission_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
