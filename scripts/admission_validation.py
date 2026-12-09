# scripts/admission_validation.py
"""Enforce ING-002's pair: a file is validated before it is admitted (B.18).

The declaration names how admit_files validates a file: the whole file read once in byte order,
the header, the column count and every value cast to its contract type, each physical record
numbered 1..n, any failure rejecting the file with per-column counts, a business-rule break
left to the silver quarantine, and the duration logged inside the task's 60 min timeout
(timeline, page 18, A.1). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "admission_validation"
POLICY = ROOT / "policies" / "runs" / "admission_validation"
ENTRYPOINT = "data.runs.admission_validation.deny"
VALIDATION = "contracts/admission-validation.toml"
COMMAND = "admission-validation:gate"


class AdmissionValidation(Contract):
    """The committed declaration of how a file is validated before admission."""

    CONTRACT_ID: ClassVar[str] = "admission-validation/v1"
    contract: Literal["admission-validation/v1"]
    read_passes: int
    read_order: str = Field(min_length=1)
    checks: list[str] = Field(min_length=1)
    record_numbering: str = Field(min_length=1)
    on_failure: str = Field(min_length=1)
    business_rule_breaks: str = Field(min_length=1)
    timeout_minutes: int
    duration_logged: bool


def observe(root: Path = ROOT) -> AdmissionValidation:
    """Read the declaration, validated at the boundary."""
    return from_document(
        AdmissionValidation, tomllib.loads((root / VALIDATION).read_text(encoding="utf-8"))
    )


def judge(observed: AdmissionValidation) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AdmissionValidation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "validation_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed validation declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{VALIDATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "validation_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a file is validated once, in full, before it is admitted"
    return enforce(announce(COMMAND, decision, "validation_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
