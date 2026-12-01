# scripts/definition_of_done.py
"""Done means owned and evidenced (F.20, GOV-003).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation lists the declared roles
and each plan step with its owner, its backup and whether each done_when entry has evidence
on the ref. definition-of-done/v1 validates the shape; runs.definition_of_done decides.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "definition_of_done"
POLICY = ROOT / "policies" / "runs" / "definition_of_done"
ENTRYPOINT = "data.runs.definition_of_done.deny"


class EvidencedEntry(Contract):
    """One done_when entry, and whether the ref holds its evidence."""

    entry: str
    evidenced: bool


class OwnedStep(Contract):
    """One plan step with its owner, its backup and its entries."""

    id: str
    owner: str
    backup: str
    done: bool
    entries: tuple[EvidencedEntry, ...]


class DefinitionOfDone(Contract):
    """definition-of-done/v1: the declared roles and every step judged against them."""

    CONTRACT_ID: ClassVar[str] = "definition-of-done/v1"
    contract: Literal["definition-of-done/v1"] = "definition-of-done/v1"
    roles: tuple[str, ...]
    steps: tuple[OwnedStep, ...]


def judge(observed: DefinitionOfDone) -> tuple[Decision, str]:
    """runs.definition_of_done's decision over the observed steps."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
