# scripts/extended_gold.py
"""Enforce GLD-004: the extended gold energy-price data product (B.39).

The declaration fixes how gold is extended (timeline, pages 8 and 12): one new table,
gold_energy_price_hourly, at county x hour, energy summed over segments plus that hour's one
price, built only from the existing gold fact and silver prices, under the same county row filter
and the same two group grants; the change adds only that table's code and one job task, existing
tables' content fingerprints do not change, and its chart is added without editing other
datasets. A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "extended_gold"
POLICY = ROOT / "policies" / "runs" / "extended_gold"
ENTRYPOINT = "data.runs.extended_gold.deny"
DECLARATION = "contracts/extended-gold.toml"
COMMAND = "extended-gold:gate"


class ExtendedGold(Contract):
    """The committed declaration of how gold is extended with the energy-price product."""

    CONTRACT_ID: ClassVar[str] = "extended-gold/v1"
    contract: Literal["extended-gold/v1"]
    table: str = Field(min_length=1)
    grain: str = Field(min_length=1)
    energy: str = Field(min_length=1)
    price: str = Field(min_length=1)
    built_from: str = Field(min_length=1)
    row_filter: str = Field(min_length=1)
    grants: str = Field(min_length=1)
    change_scope: str = Field(min_length=1)
    existing_fingerprints: str = Field(min_length=1)
    chart: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ExtendedGold:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ExtendedGold,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ExtendedGold) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ExtendedGold, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "extended_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed extension declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "extended_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "gold is extended by one county-hour price table that alters nothing existing"
    return enforce(announce(COMMAND, decision, "extended_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
