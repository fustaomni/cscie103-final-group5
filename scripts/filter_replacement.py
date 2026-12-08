# scripts/filter_replacement.py
"""Enforce SEC-010's pair: replacing the row filter keeps owner, grants and rows (D.25).

The replaced function keeps its owner, has its grants re-applied, still filters all three
tables, reruns tests a, b, c, k and l, and shows no test user more rows than before. A record
breaking any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "filter_replacement"
POLICY = ROOT / "policies" / "runs" / "filter_replacement"
ENTRYPOINT = "data.runs.filter_replacement.deny"
REPLACEMENT = "contracts/filter-replacement.toml"
COMMAND = "filter-replacement:gate"


class FilterReplacement(Contract):
    """The committed record of the last row-filter function replacement."""

    CONTRACT_ID: ClassVar[str] = "filter-replacement/v1"
    contract: Literal["filter-replacement/v1"]
    function: str = Field(min_length=1)
    owner_before: str = Field(min_length=1)
    owner_after: str = Field(min_length=1)
    grants_reapplied: bool = Field(strict=True)
    tables: list[str]
    reran: list[str]
    rows_before: dict[str, int]
    rows_after: dict[str, int]


class FilterReplacementCheck(Contract):
    """The replacement record, as the policy reads it."""

    function: str
    owner_before: str
    owner_after: str
    grants_reapplied: bool
    tables: list[str]
    reran: list[str]
    rows_before: dict[str, int]
    rows_after: dict[str, int]


def observe(root: Path = ROOT) -> FilterReplacementCheck:
    """Read the record, validated at the boundary."""
    declared = from_document(
        FilterReplacement, tomllib.loads((root / REPLACEMENT).read_text(encoding="utf-8"))
    )
    return FilterReplacementCheck(
        function=declared.function,
        owner_before=declared.owner_before,
        owner_after=declared.owner_after,
        grants_reapplied=declared.grants_reapplied,
        tables=declared.tables,
        reran=declared.reran,
        rows_before=declared.rows_before,
        rows_after=declared.rows_after,
    )


def judge(observed: FilterReplacementCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FilterReplacementCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "replacement_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the replacement record, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{REPLACEMENT} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "replacement_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the replaced row filter keeps its owner, grants, tables and rows"
    return enforce(announce(COMMAND, decision, "replacement_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
