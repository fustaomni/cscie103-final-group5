# scripts/worktree_adopt.py
"""worktree:adopt's decision: origin holds the branch and no local copy diverged (D.564).

OBSERVED IN worktree.py, DECIDED HERE: runs.worktree_adopt judges the typed observation, so a
refusal is a policy decision with its registered code, never a branch on prose.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "worktree_adopt"
POLICY = ROOT / "policies" / "runs" / "worktree_adopt"
ENTRYPOINT = "data.runs.worktree_adopt.deny"


class Adoption(Contract):
    """worktree-adopt/v1: what adopting a branch observed before any worktree exists."""

    CONTRACT_ID: ClassVar[str] = "worktree-adopt/v1"

    contract: Literal["worktree-adopt/v1"] = "worktree-adopt/v1"
    branch: str
    held: bool
    diverged: bool


def judge(adoption: Adoption) -> tuple[Decision, str]:
    """The decision runs.worktree_adopt reaches, with its reasons."""
    found = evaluate(adoption, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
