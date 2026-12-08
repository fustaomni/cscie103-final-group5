# scripts/availability_cutoffs.py
"""Enforce INT-005's pair: source-time and availability cutoffs (F.31).

The declaration names each batch's two cutoffs, how features and gold are read against them,
that file arrival time never sets one, that corrections to old dates still land in gold, and
that admission and eligibility are per source (timeline, page 9). A change that loosens any of
these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "availability_cutoffs"
POLICY = ROOT / "policies" / "runs" / "availability_cutoffs"
ENTRYPOINT = "data.runs.availability_cutoffs.deny"
DECLARATION = "contracts/availability-cutoffs.toml"
COMMAND = "availability-cutoffs:gate"


class AvailabilityCutoffs(Contract):
    """The committed declaration of each batch's source-time and availability cutoffs."""

    CONTRACT_ID: ClassVar[str] = "availability-cutoffs/v1"
    contract: Literal["availability-cutoffs/v1"]
    cutoffs: list[str] = Field(min_length=1)
    features: str = Field(min_length=1)
    feature_rule: str = Field(min_length=1)
    arrival_time: str = Field(min_length=1)
    gold_read: str = Field(min_length=1)
    reporting_filter: str = Field(min_length=1)
    corrections: str = Field(min_length=1)
    admission: str = Field(min_length=1)
    eligibility: str = Field(min_length=1)


def observe(root: Path = ROOT) -> AvailabilityCutoffs:
    """Read the declaration, validated at the boundary."""
    return from_document(
        AvailabilityCutoffs,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: AvailabilityCutoffs) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AvailabilityCutoffs, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "cutoffs_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed availability-cutoffs declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "cutoffs_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "two declared cutoffs per batch, never arrival time, admitted per source"
    return enforce(announce(COMMAND, decision, "cutoffs_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
