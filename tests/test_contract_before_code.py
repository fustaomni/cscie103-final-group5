# tests/test_contract_before_code.py
"""Code lands only under a contract approved before its pull request began (D.612).

REAL OPA JUDGES EVERY PROOF: contract-before-code/v1 validates the observation and
merge.contract_before_code decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

from typing import Literal

import contract_before_code
from contract_before_code import Approval, ContractBeforeCode, GovernedStep

BASE = "4d1602ab2561875a2ab57a1b531255083cc8da30"
HEAD = "9b1c0de5f2a4c6e8a0b2d4f6a8c0e2b4d6f8a0c2"
OTHER = "1f3e5d7c9b0a2f4e6d8c0b2a4f6e8d0c2b4a6f8e"
State = Literal["draft", "approved"]


def _approval(
    *, merged: bool = True, checks_passed: bool = True, passed_head: str = HEAD
) -> Approval:
    """The approving pull request: by default merged, its checks passed on HEAD."""
    return Approval(
        pr=7, merged=merged, checks_passed=checks_passed, head=HEAD, passed_head=passed_head
    )


def _judged(
    *,
    state: State,
    approved_in_range: bool,
    approval: Approval | None = None,
    policy_ref: str = BASE,
    touches_code: bool = False,
    contracts_named: bool = True,
    pre_merge_open: tuple[str, ...] = (),
) -> tuple[str, str]:
    governed = GovernedStep(
        step="D.9",
        contract="trips/v1",
        state=state,
        approved_in_range=approved_in_range,
        approval=_approval() if approval is None else approval,
        touches_code=touches_code,
        contracts_named=contracts_named,
        pre_merge_open=pre_merge_open,
    )
    observed = ContractBeforeCode(base=BASE, policy_ref=policy_ref, steps=(governed,))
    decision, said = contract_before_code.judge(observed)
    return decision.action, said


def test_code_governed_by_a_contract_approved_before_the_range_proceeds() -> None:
    """D.612: the passing case, so each refusal below is the rule biting."""
    action, said = _judged(state="approved", approved_in_range=False)
    assert action == "proceed", said


def test_code_governed_by_a_draft_contract_is_refused() -> None:
    """D.612: a step whose governing contract is still a draft does not land."""
    action, said = _judged(state="draft", approved_in_range=False)
    assert action != "proceed"
    assert "trips/v1, which is still a draft" in said


def test_a_contract_approved_after_the_merge_base_is_refused() -> None:
    """D.612: approving the contract inside the same pull request is too late."""
    action, said = _judged(state="approved", approved_in_range=True)
    assert action != "proceed"
    assert "after its merge-base" in said


def test_an_approval_is_a_merged_pull_request_whose_required_checks_passed() -> None:
    """C.1: an approval counts only as a merged pull request whose required checks passed."""
    for approval in (_approval(merged=False), _approval(checks_passed=False)):
        action, said = _judged(state="approved", approved_in_range=False, approval=approval)
        assert action != "proceed"
        assert "D.9: trips/v1 has no merged approval whose checks passed" in said


def test_an_approval_counts_only_for_the_head_that_passed() -> None:
    """C.1: checks that passed on another head do not approve this one."""
    approval = _approval(passed_head=OTHER)
    action, said = _judged(state="approved", approved_in_range=False, approval=approval)
    assert action != "proceed"
    assert f"D.9: trips/v1 approved at {HEAD}, checks passed at {OTHER}" in said


def test_the_gate_judges_with_the_base_branch_policy() -> None:
    """C.1: a pull request cannot loosen the policy that judges it."""
    action, said = _judged(state="approved", approved_in_range=False, policy_ref=OTHER)
    assert action != "proceed"
    assert f"not the base branch policy at {BASE}" in said


def test_a_step_touching_src_without_its_contracts_is_refused() -> None:
    """F.122: a step changing src or resources lands only when it names its contracts."""
    action, said = _judged(state="approved", approved_in_range=False, touches_code=True)
    assert action == "proceed", said
    action, said = _judged(
        state="approved", approved_in_range=False, touches_code=True, contracts_named=False
    )
    assert action != "proceed"
    assert "D.9 touches src or resources and names no governing contract" in said


def test_a_step_touching_src_before_its_pre_merge_steps_is_refused() -> None:
    """F.122: a step changing code before its contracts' pre-merge steps are done is refused."""
    action, said = _judged(
        state="approved", approved_in_range=False, touches_code=True, pre_merge_open=("B.25",)
    )
    assert action != "proceed"
    assert "D.9 touches src or resources before its pre-merge steps B.25 are done" in said
