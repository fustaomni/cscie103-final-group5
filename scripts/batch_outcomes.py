# scripts/batch_outcomes.py
"""Enforce REL-001: a batch's outcomes stay separate (F.41).

The declaration names the six outcomes a batch reports (data correctness, publication,
security, refresh, job run, rubric) and the closed set of values each may take. They are never
folded into one "success", and a published batch never implies that security passed. A change
that merges, drops or loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "batch_outcomes"
POLICY = ROOT / "policies" / "runs" / "batch_outcomes"
ENTRYPOINT = "data.runs.batch_outcomes.deny"
DECLARATION = "contracts/batch-outcomes.toml"
COMMAND = "batch-outcomes:gate"


class BatchOutcomes(Contract):
    """The committed declaration of the outcomes a batch reports."""

    CONTRACT_ID: ClassVar[str] = "batch-outcomes/v1"
    contract: Literal["batch-outcomes/v1"]
    outcomes: list[str] = Field(min_length=1)
    data_correctness: list[str] = Field(min_length=1)
    publication: list[str] = Field(min_length=1)
    security: list[str] = Field(min_length=1)
    refresh: list[str] = Field(min_length=1)
    job_run: list[str] = Field(min_length=1)
    rubric: list[str] = Field(min_length=1)
    combined: str = Field(min_length=1)
    published_implies_security: str = Field(min_length=1)


def observe(root: Path = ROOT) -> BatchOutcomes:
    """Read the declaration, validated at the boundary."""
    return from_document(
        BatchOutcomes,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: BatchOutcomes) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BatchOutcomes, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "outcomes_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed batch-outcomes declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "outcomes_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "six outcomes kept apart, none folded into one success"
    return enforce(announce(COMMAND, decision, "outcomes_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
