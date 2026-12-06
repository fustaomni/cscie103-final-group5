# tests/test_coding_plan.py
"""The plan holds only coding work whose state code decides (F.126).

The first proof adds one step done when a file exists, which a deck or a form satisfies, to the
committed plan and reads it refused; the second reads the committed plan and refuses any live
step that only a person could complete.
"""

from __future__ import annotations

from pathlib import Path

from coding_plan import observe, undecided
from plan_models import PathEvidence, ProjectPlan

REPO = Path(__file__).resolve().parent.parent
PERSON = "F.999"


def _with_a_step_a_person_completes(plan: ProjectPlan) -> ProjectPlan:
    """The plan with one more step, done when a deck exists."""
    deck = plan.steps[0].model_copy(
        update={"id": PERSON, "done_when": (PathEvidence(kind="path", path="docs/deck.pdf"),)}
    )
    return plan.model_copy(update={"steps": (*plan.steps, deck)})


def test_a_live_step_whose_completion_needs_a_person_is_refused() -> None:
    """F.126: a step done when a file exists, which a deck or a form satisfies, is refused."""
    plan = observe(REPO)
    assert PERSON not in undecided(plan), PERSON
    assert undecided(_with_a_step_a_person_completes(plan))[-1:] == (PERSON,)


def test_every_live_step_is_decided_by_a_proof_or_a_task() -> None:
    """F.126: the committed plan holds no live step that only a person could complete."""
    plan = observe(REPO)
    assert plan.steps, "the plan holds no live step, so the rule proves nothing"
    assert undecided(plan) == (), undecided(plan)
