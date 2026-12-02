# scripts/onboarding.py
"""A role's machine runs the project toolchain (A.23).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is contracts/onboarding.toml:
each record names a role, its platform, its nix:contract outcome and that run's id.
onboarding/v1 validates the shape; runs.onboarding decides.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract, from_document
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "onboarding"
POLICY = ROOT / "policies" / "runs" / "onboarding"
ENTRYPOINT = "data.runs.onboarding.deny"
RECORDS = "contracts/onboarding.toml"


class Onboarded(Contract):
    """One role's machine, as its nix:contract run left it."""

    role: str
    platform: str
    outcome: str
    run_id: str


class Onboarding(Contract):
    """onboarding/v1: every role recorded onboarded."""

    CONTRACT_ID: ClassVar[str] = "onboarding/v1"
    contract: Literal["onboarding/v1"] = "onboarding/v1"
    records: tuple[Onboarded, ...]


def observe(root: Path = ROOT) -> Onboarding:
    """The committed records, validated at the boundary."""
    text = (root / RECORDS).read_text(encoding="utf-8")
    return from_document(Onboarding, tomllib.loads(text))


def judge(observed: Onboarding) -> tuple[Decision, str]:
    """runs.onboarding's decision over the recorded machines."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
