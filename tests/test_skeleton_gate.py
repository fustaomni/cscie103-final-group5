# tests/test_skeleton_gate.py
"""The walking skeleton is gated before its run (F.21, INT-001).

REAL OPA JUDGES EVERY PROOF: skeleton-gate/v1 validates the observation and runs.skeleton_gate
decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import skeleton_gate
from skeleton_gate import Governed, SkeletonGate

CHECKS = (
    Governed(component="Bronze", governs="ING-005"),
    Governed(component="Silver", governs="SLV-001"),
)
COMPONENTS = ("Bronze", "Silver")
REGISTERED = ("ING-005", "SLV-001")


def _judged(
    *, checks: tuple[Governed, ...] = CHECKS, components: tuple[str, ...] = COMPONENTS
) -> tuple[str, str]:
    observed = SkeletonGate(checks=checks, components=components, registered=REGISTERED)
    decision, said = skeleton_gate.judge(observed)
    return decision.action, said


def test_a_governed_skeleton_proceeds() -> None:
    """F.21: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_skeleton_missing_a_check_is_refused() -> None:
    """F.21: a skeleton change that drops a governed check is refused by the check's name."""
    action, said = _judged(components=("Bronze",))
    assert action != "proceed"
    assert "Silver" in said


def test_a_check_naming_an_unregistered_contract_is_refused() -> None:
    """F.21: a check may name only a contract the registry holds."""
    checks = (CHECKS[0], Governed(component="Silver", governs="XYZ-999"))
    action, said = _judged(checks=checks)
    assert action != "proceed"
    assert "XYZ-999" in said


def test_the_committed_skeleton_is_governed() -> None:
    """F.21: all nine committed checks are governed by contracts the committed registry holds."""
    observed = skeleton_gate.observe()
    assert len(observed.components) == 9, observed.components
    decision, said = skeleton_gate.judge(observed)
    assert decision.action == "proceed", said
