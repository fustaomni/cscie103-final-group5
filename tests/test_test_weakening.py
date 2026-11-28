# tests/test_test_weakening.py
"""A pull request may not weaken a proof without a declared exception (F.19, GOV-002).

REAL OPA JUDGES EVERY PROOF: test-weakening/v1 validates the observation and
runs.test_weakening decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

from datetime import date

import proof_weakening
from proof_weakening import ProofWeakening, Weakening, WeakeningException

TODAY = date(2026, 11, 27)
PROOF = (
    "tests/test_contracts_gate.py::test_every_layer_schema_is_a_contract_approved_before_its_code"
)
SKIP = "tests/test_definition_of_done.py::test_a_backup_that_is_its_owner_is_refused"
MUTANT = "contracts/mutations/f20.toml::backup-equal-to-owner-ignored"
REASON = "the proof moves to the flake check in the same pull request"


def _judged(
    *weakenings: Weakening, exceptions: tuple[WeakeningException, ...] = ()
) -> tuple[str, str]:
    observed = ProofWeakening(today=TODAY, weakenings=weakenings, exceptions=exceptions)
    decision, said = proof_weakening.judge(observed)
    return decision.action, said


def test_a_range_that_weakens_nothing_proceeds() -> None:
    """F.19: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_removed_proof_without_an_exception_is_refused() -> None:
    """F.19: a proof the base branch held cannot vanish without a declared exception."""
    action, said = _judged(Weakening(kind="proof", target=PROOF))
    assert action != "proceed"
    assert PROOF in said


def test_a_new_skip_or_xfail_without_an_exception_is_refused() -> None:
    """F.19: a new skip or xfail silences a proof, so it needs an exception."""
    action, said = _judged(Weakening(kind="skip", target=SKIP))
    assert action != "proceed"
    assert SKIP in said


def test_a_removed_mutant_or_killer_without_an_exception_is_refused() -> None:
    """F.19: a mutant or killer removed in the range lets a weakened proof go unseen."""
    action, said = _judged(Weakening(kind="mutant", target=MUTANT))
    assert action != "proceed"
    assert MUTANT in said


def test_a_live_exception_lets_the_weakening_proceed() -> None:
    """F.19: a declared, unexpired exception is the one way to weaken a proof."""
    live = WeakeningException(target=PROOF, expires=date(2026, 12, 31), reason=REASON)
    action, said = _judged(Weakening(kind="proof", target=PROOF), exceptions=(live,))
    assert action == "proceed", said


def test_an_expired_exception_is_refused() -> None:
    """F.19: an exception past its expiry no longer covers the weakening."""
    stale = WeakeningException(target=PROOF, expires=date(2026, 11, 26), reason=REASON)
    action, said = _judged(Weakening(kind="proof", target=PROOF), exceptions=(stale,))
    assert action != "proceed"
    assert "expired" in said
