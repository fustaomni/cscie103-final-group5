# scripts/material_joins.py
"""Enforce SRC-008's pair: each material join's declared type, policy and row rule (C.19).

Each material join declares its type (left or inner), its unmatched policy (retain, quarantine or
exclude), the row-count rule its type and policy imply, the unmatched keys it tolerates and its
grain. A join of another type or policy, a row rule that contradicts them, or a prices join that
tolerates any unmatched key is refused before merge. A join enters the run only once declared.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "material_joins"
POLICY = ROOT / "policies" / "runs" / "material_joins"
ENTRYPOINT = "data.runs.material_joins.deny"
JOINS = "contracts/material-joins.toml"
COMMAND = "material-joins:gate"


class MaterialJoin(Contract):
    """One material join as declared: its type, unmatched policy, row rule, limit and grain."""

    name: str = Field(min_length=1)
    type: str = Field(min_length=1)
    unmatched: str = Field(min_length=1)
    row_count: str = Field(min_length=1)
    unmatched_limit: int = Field(ge=0, strict=True)
    grain: list[str] = Field(min_length=1)


class MaterialJoins(Contract):
    """The committed declaration of every material join the run makes."""

    CONTRACT_ID: ClassVar[str] = "material-joins/v1"
    contract: Literal["material-joins/v1"]
    joins: list[MaterialJoin]


class MaterialJoinsCheck(Contract):
    """The declared joins, as the policy reads them."""

    joins: list[MaterialJoin]


def observe(root: Path = ROOT) -> MaterialJoinsCheck:
    """Read the declaration, validated at the boundary."""
    declared = from_document(
        MaterialJoins, tomllib.loads((root / JOINS).read_text(encoding="utf-8"))
    )
    return MaterialJoinsCheck(joins=declared.joins)


def judge(observed: MaterialJoinsCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MaterialJoinsCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "joins_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge every declared material join, refusing a declaration that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{JOINS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "joins_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every material join keeps its declared type, policy and row rule"
    return enforce(announce(COMMAND, decision, "joins_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
