# scripts/price_policy.py
"""Enforce GLD-003: the non-additive price policy (B.38).

Energy is additive and prices are not. The declaration fixes how gold aggregates a price: an
hourly electricity price is one value per hour, never summed or averaged across segment rows; a
daily price averages one price per hour of the day; a gas price is taken on its own day, never
weighted by how many fact rows share it; and doubling the segments leaves every reported price
unchanged (timeline, page 10). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "price_policy"
POLICY = ROOT / "policies" / "runs" / "price_policy"
ENTRYPOINT = "data.runs.price_policy.deny"
DECLARATION = "contracts/price-policy.toml"
COMMAND = "price-policy:gate"


class PricePolicy(Contract):
    """The committed declaration of how gold aggregates prices."""

    CONTRACT_ID: ClassVar[str] = "price-policy/v1"
    contract: Literal["price-policy/v1"]
    hourly_electricity_price: str = Field(min_length=1)
    across_segments: str = Field(min_length=1)
    daily_electricity_price: str = Field(min_length=1)
    gas_price: str = Field(min_length=1)
    doubled_segments: str = Field(min_length=1)


def observe(root: Path = ROOT) -> PricePolicy:
    """Read the declaration, validated at the boundary."""
    return from_document(
        PricePolicy,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: PricePolicy) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, PricePolicy, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "price_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed price declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "price_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every price in gold is non-additive: one value per hour, never summed"
    return enforce(announce(COMMAND, decision, "price_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
