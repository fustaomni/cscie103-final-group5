# scripts/contract_before_code.py
"""Code lands only under a contract approved before its pull request began (D.612).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation lists each step a
pull request's Plan-Step trailers name (D.540), the contract governing it, that
contract's registry state (D.611) and whether its approval landed inside the range.
contract-before-code/v1 validates the shape; merge.contract_before_code decides.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "contract_before_code"
POLICY = ROOT / "policies" / "merge" / "contract_before_code"
ENTRYPOINT = "data.merge.contract_before_code.deny"


class Approval(Contract):
    """The pull request that approved a contract, and the head its required checks passed on."""

    pr: int
    merged: bool
    checks_passed: bool
    head: str
    passed_head: str


class GovernedStep(Contract):
    """One plan step the range names, with the contract that governs it."""

    step: str
    contract: str
    state: Literal["draft", "approved"]
    approved_in_range: bool
    approval: Approval | None = None
    # WHAT THE STEP CHANGES AND WHAT IT NAMES (F.122): a step touching src or resources names
    # the contracts that govern it, and every pre-merge step of those contracts is done first.
    touches_code: bool = False
    contracts_named: bool = True
    pre_merge_open: tuple[str, ...] = ()


class ContractBeforeCode(Contract):
    """contract-before-code/v1: a pull request's governed steps, seen at its merge-base."""

    CONTRACT_ID: ClassVar[str] = "contract-before-code/v1"
    contract: Literal["contract-before-code/v1"] = "contract-before-code/v1"
    base: str
    policy_ref: str | None = None
    steps: tuple[GovernedStep, ...]


def judge(observed: ContractBeforeCode) -> tuple[Decision, str]:
    """merge.contract_before_code's decision over the observed range."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
