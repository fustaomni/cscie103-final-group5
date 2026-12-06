# scripts/coding_plan.py
"""The plan holds only coding work whose state code decides (F.126).

A live step is done only when code says so: at least one of its done_when entries is a proof, a
named test that fails when its rule breaks, or a task the gate runs. A step whose evidence is
only a file, a merge or a tag can be satisfied by a document, a deck, a form or a person's
action, so it is refused; such deliverables are retired as decisions and tracked outside the
plan. The proof in tests/test_coding_plan.py runs in every gate, so the refusal is the gate's.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from contract_base import from_document
from plan_models import ProjectPlan, ProofEvidence, TaskEvidence

ROOT = Path(__file__).resolve().parent.parent
PLAN = "context/plan.toml"
DECIDED_BY_CODE = (ProofEvidence, TaskEvidence)


def observe(root: Path = ROOT) -> ProjectPlan:
    """The committed plan, validated at the boundary."""
    return from_document(ProjectPlan, tomllib.loads((root / PLAN).read_text(encoding="utf-8")))


def undecided(plan: ProjectPlan) -> tuple[str, ...]:
    """Every live step that no proof and no task decides, in plan order."""
    return tuple(
        step.id
        for step in plan.steps
        if not any(isinstance(entry, DECIDED_BY_CODE) for entry in step.done_when)
    )
