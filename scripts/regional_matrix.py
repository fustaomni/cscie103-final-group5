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

from contract_base import Contract, from_document
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "regional_matrix"
POLICY = ROOT / "policies" / "runs" / "regional_matrix"
ENTRYPOINT = "data.runs.regional_matrix.deny"
MATRIX = "contracts/regional-matrix.toml"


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
