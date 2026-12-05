# tests/test_rubric_acceptance.py
"""Every rubric line is judged in a declared state (F.23, GOV-005).

REAL OPA JUDGES EVERY PROOF: rubric-acceptance/v1 validates the lines and
runs.rubric_acceptance decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import rubric_acceptance
from rubric_acceptance import RubricAcceptance, RubricLine

DECLARED = rubric_acceptance.declared_states()
ALL = DECLARED.states
DOCUMENT = ("git_commit", "artifact_hash", "reviewer_approval")


def _judged(
    *,
    states: tuple[str, ...] = ALL,
    kind: str = "DESIGN_DOCUMENT",
    fields: tuple[str, ...] = DOCUMENT,
) -> tuple[str, str]:
    line = RubricLine(line="R.1", states=states, kind=kind, fields=fields)
    observed = RubricAcceptance(declared=DECLARED, lines=(line,))
    decision, said = rubric_acceptance.judge(observed)
    return decision.action, said


def test_the_committed_states_are_the_six_gov_005_states() -> None:
    """GOV-005: six states, in order, and the two verdicts."""
    assert DECLARED.states == (
        "specified",
        "test_approved",
        "implemented",
        "executed",
        "passed",
        "independently_reviewed",
    )
    assert (DECLARED.complete, DECLARED.pending) == ("COMPLETE", "PENDING")


def test_a_complete_line_with_its_evidence_proceeds() -> None:
    """The passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_line_in_an_undeclared_state_is_refused() -> None:
    """GOV-005: a line holds only the six declared states."""
    action, said = _judged(states=(*ALL, "drafted"))
    assert action != "proceed"
    assert "drafted" in said


def test_an_accepted_line_without_evidence_is_refused() -> None:
    """GOV-005: a COMPLETE line carries every field its evidence kind requires."""
    action, said = _judged(fields=("git_commit", "artifact_hash"))
    assert action != "proceed"
    assert "reviewer_approval" in said


def test_a_line_not_yet_accepted_owes_no_evidence() -> None:
    """GOV-005: a line short of the six states stays PENDING; its evidence is not yet owed."""
    action, said = _judged(states=ALL[:-1], fields=())
    assert action == "proceed", said


def test_a_document_never_carries_a_run_id() -> None:
    """GOV-005: no run ID is ever invented for a document."""
    action, said = _judged(fields=(*DOCUMENT, "job_run_id"))
    assert action != "proceed"
    assert "job_run_id" in said


def test_an_undeclared_kind_is_refused() -> None:
    """GOV-005: the evidence kind is declared, never free text."""
    action, said = _judged(kind="VIBES")
    assert action != "proceed"
    assert "VIBES" in said


@pytest.mark.parametrize(
    "document",
    [
        pytest.param({"line": "R.1"}, id="missing-field"),
        pytest.param(
            {"line": "R.1", "states": 5, "kind": "RUNTIME", "fields": ()},
            id="wrong-type",
        ),
    ],
)
def test_a_malformed_rubric_line_fails_closed(document: dict[str, object]) -> None:
    """The boundary refuses a malformed line instead of defaulting it to pass."""
    with pytest.raises(ValidationError):
        RubricLine.model_validate(document)
