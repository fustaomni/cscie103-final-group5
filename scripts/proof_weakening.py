# scripts/proof_weakening.py
"""A test is never weakened silently (F.19, GOV-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation lists each weakening a
pull request's range makes (a removed proof, a new skip or xfail, a removed mutant or
killer, a changed fixture) beside the exceptions contracts/test-exceptions.toml declares.
test-weakening/v1 validates the shape; runs.test_weakening decides.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "test_weakening"
POLICY = ROOT / "policies" / "runs" / "test_weakening"
ENTRYPOINT = "data.runs.test_weakening.deny"


class Weakening(Contract):
    """One way the range weakens what the base branch proved."""

    kind: Literal["proof", "skip", "mutant", "fixture"]
    target: str


class WeakeningException(Contract):
    """One declared exception: what it covers, why, and until when."""

    target: str
    expires: date
    reason: str


class ProofWeakening(Contract):
    """test-weakening/v1: the range's weakenings and the exceptions declared for them."""

    CONTRACT_ID: ClassVar[str] = "test-weakening/v1"
    contract: Literal["test-weakening/v1"] = "test-weakening/v1"
    today: date
    weakenings: tuple[Weakening, ...]
    exceptions: tuple[WeakeningException, ...]


def judge(observed: ProofWeakening) -> tuple[Decision, str]:
    """runs.test_weakening's decision over the observed range."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
