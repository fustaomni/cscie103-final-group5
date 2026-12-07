# tests/test_definition_of_done.py
"""Done means owned and evidenced (F.20, GOV-003).

REAL OPA JUDGES EVERY PROOF: definition-of-done/v1 validates the observation and
runs.definition_of_done decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import definition_of_done
from definition_of_done import DefinitionOfDone, EvidencedEntry, OwnedStep

ROLES = (
    "data-engineer-platform",
    "data-engineer-ingestion",
    "data-architect",
    "bi-analyst",
    "data-scientist-model",
    "data-scientist-scoring",
)
ENTRY = (
    "tests/test_contracts_gate.py::test_every_layer_schema_is_a_contract_approved_before_its_code"
)


def _judged(
    *, owner: str = "data-architect", backup: str = "bi-analyst", evidenced: bool = True
) -> tuple[str, str]:
    step = OwnedStep(
        id="C.1",
        owner=owner,
        backup=backup,
        done=True,
        entries=(EvidencedEntry(entry=ENTRY, evidenced=evidenced),),
    )
    decision, said = definition_of_done.judge(DefinitionOfDone(roles=ROLES, steps=(step,)))
    return decision.action, said


def test_an_owned_and_evidenced_done_step_proceeds() -> None:
    """F.20: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_step_without_a_declared_owner_and_backup_is_refused() -> None:
    """F.20: an owner the roles contract does not declare cannot hold a step done."""
    action, said = _judged(owner="release-manager")
    assert action != "proceed"
    assert "release-manager" in said


def test_a_backup_that_is_its_owner_is_refused() -> None:
    """F.20: a backup must be a second role, or nobody covers the owner."""
    action, said = _judged(backup="data-architect")
    assert action != "proceed"
    assert "its own backup" in said


def test_a_done_step_missing_evidence_for_one_entry_is_refused() -> None:
    """F.20: a step is done only when every done_when entry has evidence on the ref."""
    action, said = _judged(evidenced=False)
    assert action != "proceed"
    assert ENTRY in said
