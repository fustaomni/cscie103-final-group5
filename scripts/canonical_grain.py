# scripts/canonical_grain.py
"""Enforce GLD-001: the canonical hourly fact grain (B.36).

The declaration names the one gold fact (fact_energy_hourly), its grain (county, is_business,
product_type, is_consumption, hour), its dimensions, and how its keys hold: Unity Catalog keys
are informational, so zero duplicate grain keys and zero orphan foreign keys are proven by
query. Energy is summed over eligible segments and hours, and the fact is the only gold MERGE
target (timeline, page 10). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "canonical_grain"
POLICY = ROOT / "policies" / "runs" / "canonical_grain"
ENTRYPOINT = "data.runs.canonical_grain.deny"
DECLARATION = "contracts/canonical-grain.toml"
COMMAND = "canonical-grain:gate"


class CanonicalGrain(Contract):
    """The committed declaration of the canonical hourly fact."""

    CONTRACT_ID: ClassVar[str] = "canonical-grain/v1"
    contract: Literal["canonical-grain/v1"]
    fact_table: str = Field(min_length=1)
    grain: list[str] = Field(min_length=1)
    grain_unit: str = Field(min_length=1)
    foreign_keys: list[str] = Field(min_length=1)
    key_constraints: str = Field(min_length=1)
    duplicate_keys: str = Field(min_length=1)
    orphan_keys: str = Field(min_length=1)
    energy: str = Field(min_length=1)
    merge_target: str = Field(min_length=1)


def observe(root: Path = ROOT) -> CanonicalGrain:
    """Read the declaration, validated at the boundary."""
    return from_document(
        CanonicalGrain,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: CanonicalGrain) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CanonicalGrain, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "grain_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed canonical-grain declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "grain_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one hourly fact, one grain, keys proven by query"
    return enforce(announce(COMMAND, decision, "grain_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
