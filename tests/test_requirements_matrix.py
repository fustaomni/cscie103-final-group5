# tests/test_requirements_matrix.py
"""Every course requirement is gated by what proves it (F.278).

REAL OPA JUDGES EVERY PROOF: requirements-coverage/v1 carries the observed matrix and
runs.requirements_matrix decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

import requirements_matrix
from requirements_matrix import ArtifactRequirement, CodeRow, RequirementsMatrix

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS = ("DESIGN_DOCUMENT", "PRESENTATION", "PARTICIPATION")


def _code(**overrides: object) -> CodeRow:
    row: dict[str, object] = {
        "id": "GOV-001",
        "accepted_by": "gate",
        "known": True,
        "pre_merge": ("C.1",),
        "deployed": ("F.47",),
    }
    return CodeRow.model_validate({**row, **overrides})


def _artifact(**overrides: object) -> ArtifactRequirement:
    row: dict[str, object] = {
        "id": "DECK",
        "title": "The final presentation deck",
        "kind": "PRESENTATION",
        "artifact": "the deck version, its rehearsal record and its Canvas confirmation",
        "accepted_by": "artifact",
    }
    return ArtifactRequirement.model_validate({**row, **overrides})


def _judged(
    *,
    code: tuple[CodeRow, ...] = (),
    artifacts: tuple[ArtifactRequirement, ...] = (),
    unmatrixed: tuple[str, ...] = (),
) -> tuple[str, str]:
    observed = RequirementsMatrix(
        code=code or (_code(),),
        artifacts=artifacts or (_artifact(),),
        document_kinds=DOCUMENTS,
        unmatrixed=unmatrixed,
    )
    decision, said = requirements_matrix.judge(observed)
    return decision.action, said


def test_the_committed_matrix_proceeds() -> None:
    """On this checkout every obligation is a requirement, proven before merge and deployed."""
    decision, said = requirements_matrix.judge(requirements_matrix.observe(ROOT))
    assert decision.action == "proceed", said


def test_every_code_requirement_names_a_pre_merge_proof_and_a_deployed_check() -> None:
    """A code requirement is proven before merge and checked against the deployed system."""
    action, said = _judged()
    assert action == "proceed", said
    action, said = _judged(code=(_code(pre_merge=()),))
    assert action != "proceed"
    assert "pre-merge" in said
    action, said = _judged(code=(_code(deployed=()),))
    assert action != "proceed"
    assert "deployed" in said


def test_a_non_code_requirement_is_gated_on_its_artifact_alone() -> None:
    """The deck or the ratings carry an artifact under a document kind, never a run."""
    action, said = _judged(artifacts=(_artifact(artifact=""),))
    assert action != "proceed"
    assert "DECK" in said
    action, said = _judged(artifacts=(_artifact(kind="RUNTIME"),))
    assert action != "proceed"
    assert "RUNTIME" in said


def test_a_requirement_accepted_from_a_ui_click_through_is_refused() -> None:
    """No requirement is accepted from a UI click-through."""
    action, said = _judged(code=(_code(accepted_by="ui"),))
    assert action != "proceed"
    assert "click-through" in said


def test_an_unknown_or_unmatrixed_obligation_is_refused() -> None:
    """The matrix and the load-bearing order agree both ways."""
    action, said = _judged(code=(_code(id="XYZ-001", known=False),))
    assert action != "proceed"
    assert "XYZ-001" in said
    action, said = _judged(unmatrixed=("GOV-002",))
    assert action != "proceed"
    assert "GOV-002" in said


def test_the_requirements_matrix_gate_runs_in_ci() -> None:
    """check_all runs the gate, so the matrix is enforced before merge."""
    gates = (ROOT / "scripts" / "check_all.py").read_text(encoding="utf-8")
    assert '"scripts/requirements_matrix.py"' in gates


def test_a_malformed_code_row_fails_closed() -> None:
    """The boundary refuses a malformed row instead of defaulting it to pass."""
    with pytest.raises(ValidationError):
        CodeRow.model_validate({"id": "GOV-001", "known": "maybe"})
