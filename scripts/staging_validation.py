# scripts/staging_validation.py
"""Enforce PUB-003: a staging attempt is published only on an all-true verdict (B.43).

The declaration fixes the write-audit-publish gate (timeline, page 8): only the job identity
writes report_staging; each attempt is bound to its manifest, both staging fingerprints and the
security contract hash; one typed verdict row holds all eight checks; only an all-true verdict
is VERIFIED; and any false check rejects the attempt. A change that loosens any of these is
refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "staging_validation"
POLICY = ROOT / "policies" / "runs" / "staging_validation"
ENTRYPOINT = "data.runs.staging_validation.deny"
DECLARATION = "contracts/staging-validation.toml"
COMMAND = "staging-validation:gate"


class StagingValidation(Contract):
    """The committed declaration of how a staging attempt earns its publication."""

    CONTRACT_ID: ClassVar[str] = "staging-validation/v1"
    contract: Literal["staging-validation/v1"]
    stager: str = Field(min_length=1)
    bound_to: list[str] = Field(min_length=1)
    checks: list[str] = Field(min_length=1)
    publish_when: str = Field(min_length=1)
    otherwise: str = Field(min_length=1)


def observe(root: Path = ROOT) -> StagingValidation:
    """Read the declaration, validated at the boundary."""
    return from_document(
        StagingValidation,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: StagingValidation) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StagingValidation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "staging_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed staging-validation declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "staging_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "only an all-true verdict on a bound staging attempt is published"
    return enforce(announce(COMMAND, decision, "staging_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
