# scripts/regional_matrix.py
"""Each county-scoped reader sees exactly its rows (D.15, SEC-004).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is
contracts/regional-matrix.toml. regional-matrix/v1 validates it; runs.regional_matrix refuses
a required case left undeclared and a case that names no expected rows.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "regional_matrix"
POLICY = ROOT / "policies" / "runs" / "regional_matrix"
ENTRYPOINT = "data.runs.regional_matrix.deny"
MATRIX = "contracts/regional-matrix.toml"
COMMAND = "regional-matrix:gate"


class Case(Contract):
    """One access case: its reader, whether it sees rows, and the rows it must see."""

    case: str
    reader: str
    positive: bool
    expected_rows: str


class RegionalMatrix(Contract):
    """regional-matrix/v1: contracts/regional-matrix.toml."""

    CONTRACT_ID: ClassVar[str] = "regional-matrix/v1"
    contract: Literal["regional-matrix/v1"] = "regional-matrix/v1"
    required: tuple[str, ...]
    cases: tuple[Case, ...]


def observe(root: Path = ROOT) -> RegionalMatrix:
    """The committed regional matrix, validated at the boundary."""
    text = (root / MATRIX).read_text(encoding="utf-8")
    return from_document(RegionalMatrix, tomllib.loads(text))


def judge(observed: RegionalMatrix) -> tuple[Decision, str]:
    """runs.regional_matrix's decision over the declared cases."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RegionalMatrix, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "matrix_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The regional matrix gate (D.64): observed, judged by runs.regional_matrix, in one pass."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{MATRIX} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "regional_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.cases)} case(s), every required case declared with its rows"
    return enforce(announce(COMMAND, decision, "cases_declared", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
