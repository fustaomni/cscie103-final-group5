# tests/test_contract_before_code.py
"""Code lands only under a contract approved before its pull request began (D.612).

REAL OPA JUDGES EVERY PROOF: contract-before-code/v1 validates the observation and
merge.contract_before_code decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

from typing import Literal

import contract_before_code
from contract_before_code import ContractBeforeCode, GovernedStep

BASE = "4d1602ab2561875a2ab57a1b531255083cc8da30"
State = Literal["draft", "approved"]


def _judged(*, state: State, approved_in_range: bool) -> tuple[str, str]:
    governed = GovernedStep(
        step="D.9",
        contract="trips/v1",
        state=state,
        approved_in_range=approved_in_range,
    )
    observed = ContractBeforeCode(base=BASE, steps=(governed,))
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
