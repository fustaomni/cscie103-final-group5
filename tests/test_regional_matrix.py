# tests/test_regional_matrix.py
"""Each county-scoped reader sees exactly its rows (D.15, SEC-004).

REAL OPA JUDGES EVERY PROOF: regional-matrix/v1 validates the observation and
runs.regional_matrix decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import regional_matrix
from regional_matrix import Case, RegionalMatrix

HARJU = Case(
    case="a",
    reader="harju_readers",
    positive=True,
    expected_rows="report_published rows where county is Harju",
)


def _judged(
    *, required: tuple[str, ...] = ("a",), cases: tuple[Case, ...] = (HARJU,)
) -> tuple[str, str]:
    observed = RegionalMatrix(required=required, cases=cases)
    decision, said = regional_matrix.judge(observed)
    return decision.action, said


def test_a_declared_case_with_its_rows_proceeds() -> None:
    """D.15: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_security_change_leaving_a_case_undeclared_is_refused() -> None:
    """D.15: a required case no entry declares is refused by its id."""
    action, said = _judged(required=("a", "b"))
    assert action != "proceed"
    assert "case b is required" in said


def test_a_case_without_its_expected_rows_is_refused() -> None:
    """D.15: a case that names its reader but no rows is refused."""
    bare = HARJU.model_copy(update={"expected_rows": ""})
    action, said = _judged(cases=(bare,))
    assert action != "proceed"
    assert "case a names reader harju_readers" in said


def test_the_committed_matrix_proceeds() -> None:
    """D.15: the committed cases a to l are all declared, each with its rows."""
    observed = regional_matrix.observe()
    assert len(observed.cases) == 12, "the committed matrix declares fewer than 12 cases"
    decision, said = regional_matrix.judge(observed)
    assert decision.action == "proceed", said
