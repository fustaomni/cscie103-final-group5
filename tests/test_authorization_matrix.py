# tests/test_authorization_matrix.py
"""Access is granted only by declaration (D.14, SEC-001).

REAL OPA JUDGES EVERY PROOF: authorization-matrix/v1 validates the observation and
runs.authorization_matrix decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import authorization_matrix
from authorization_matrix import Authorization, Grant, Permit, Role

READER = "${var.reader_principal}"
ROW = Role(
    role="team-reader",
    principal=READER,
    permits=(Permit(object="schema:${var.schema}", actions=("USE_SCHEMA", "SELECT")),),
)


def _judged(*, principal: str = READER, action: str = "SELECT") -> tuple[str, str]:
    grant = Grant(object="schema:${var.schema}", principal=principal, action=action)
    decision, said = authorization_matrix.judge(Authorization(roles=(ROW,), grants=(grant,)))
    return decision.action, said


def test_a_grant_inside_its_row_proceeds() -> None:
    """D.14: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_grant_no_role_declares_is_refused() -> None:
    """D.14: a principal no role names is granted nothing."""
    action, said = _judged(principal="account users")
    assert action != "proceed"
    assert "account users" in said


def test_a_role_acting_outside_its_row_is_refused() -> None:
    """D.14: a declared role is granted only the actions its row permits."""
    action, said = _judged(action="MODIFY")
    assert action != "proceed"
    assert "MODIFY" in said


def test_the_committed_grants_proceed() -> None:
    """D.14: the bundle's grants on this ref are judged against the committed matrix."""
    observed = authorization_matrix.observe()
    assert observed.grants, "the bundle declares no grant, so nothing was judged"
    decision, said = authorization_matrix.judge(observed)
    assert decision.action == "proceed", said
