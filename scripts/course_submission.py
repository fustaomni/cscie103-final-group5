# scripts/course_submission.py
"""Enforce REL-005's pair: presentation and course submission (F.45).

The declaration names the deck's limit (20 slides), the time (15 minutes plus 5 of Q&A), who
presents (all six live, a recorded segment for anyone absent), and how the submission is made
and checked: Canvas before the deadline, a non-author opening each export outside the
workspace, each member's own ratings, and the group form from the meeting log (timeline,
pages 15 and 16). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "course_submission"
POLICY = ROOT / "policies" / "runs" / "course_submission"
ENTRYPOINT = "data.runs.course_submission.deny"
DECLARATION = "contracts/course-submission.toml"
COMMAND = "course-submission:gate"


class CourseSubmission(Contract):
    """The committed declaration of how the group presents and submits."""

    CONTRACT_ID: ClassVar[str] = "course-submission/v1"
    contract: Literal["course-submission/v1"]
    slides_max: int = Field(gt=0)
    present_minutes: int = Field(gt=0)
    qa_minutes: int = Field(gt=0)
    presenters: str = Field(min_length=1)
    absent_member: str = Field(min_length=1)
    submission: str = Field(min_length=1)
    export_check: str = Field(min_length=1)
    ratings: str = Field(min_length=1)
    group_form: str = Field(min_length=1)


def observe(root: Path = ROOT) -> CourseSubmission:
    """Read the declaration, validated at the boundary."""
    return from_document(
        CourseSubmission,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: CourseSubmission) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CourseSubmission, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "submission_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed course-submission declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "submission_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "20 slides, 15 plus 5 minutes, all six present, submitted and checked"
    return enforce(announce(COMMAND, decision, "submission_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
