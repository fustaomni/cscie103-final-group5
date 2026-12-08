# scripts/parser_parity.py
"""Enforce ING-009's pair: the Python and Spark parsers agree on every row (B.22).

Both parsers read the shared fixture with one supported dialect, compare typed records keyed by
source_row_number, cover every declared case, and differ on no row. A declaration breaking any
of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "parser_parity"
POLICY = ROOT / "policies" / "runs" / "parser_parity"
ENTRYPOINT = "data.runs.parser_parity.deny"
PARITY = "contracts/parser-parity.toml"
COMMAND = "parser-parity:gate"


class ParserParity(Contract):
    """The committed parity record of the two parsers."""

    CONTRACT_ID: ClassVar[str] = "parser-parity/v1"
    contract: Literal["parser-parity/v1"]
    compared_by: str = Field(min_length=1)
    typed: bool = Field(strict=True)
    cases: list[str]
    differences: list[int]
    dialect: dict[str, str | bool]


class ParserParityCheck(Contract):
    """The parity record, as the policy reads it."""

    compared_by: str
    typed: bool
    cases: list[str]
    differences: list[int]
    dialect: dict[str, str | bool]


def observe(root: Path = ROOT) -> ParserParityCheck:
    """Read the record, validated at the boundary."""
    declared = from_document(
        ParserParity, tomllib.loads((root / PARITY).read_text(encoding="utf-8"))
    )
    return ParserParityCheck(
        compared_by=declared.compared_by,
        typed=declared.typed,
        cases=declared.cases,
        differences=declared.differences,
        dialect=declared.dialect,
    )


def judge(observed: ParserParityCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ParserParityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "parity_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the parity record, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{PARITY} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "parity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the Python and Spark parsers agree on every typed row of the shared fixture"
    return enforce(announce(COMMAND, decision, "parity_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
