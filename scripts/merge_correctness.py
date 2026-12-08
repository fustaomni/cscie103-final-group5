# scripts/merge_correctness.py
"""Enforce GLD-002: set-based gold MERGE correctness (B.37).

The declaration names the reconciliation's source (valid silver summed up to the reporting cutoff
block, over the whole pinned snapshot) and the MERGE's behaviour on the grain: update a changed
total, leave an equal one, insert a new key, delete a key the source no longer holds, and change
nothing on a retry (timeline, page 11). A change that loosens any of these is refused before it
merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "merge_correctness"
POLICY = ROOT / "policies" / "runs" / "merge_correctness"
ENTRYPOINT = "data.runs.merge_correctness.deny"
DECLARATION = "contracts/merge-correctness.toml"
COMMAND = "merge-correctness:gate"


class MergeCorrectness(Contract):
    """The committed declaration of how gold is reconciled with silver."""

    CONTRACT_ID: ClassVar[str] = "merge-correctness/v1"
    contract: Literal["merge-correctness/v1"]
    source: str = Field(min_length=1)
    snapshot: str = Field(min_length=1)
    merge_on: str = Field(min_length=1)
    changed_total: str = Field(min_length=1)
    equal_total: str = Field(min_length=1)
    new_key: str = Field(min_length=1)
    not_matched_by_source: str = Field(min_length=1)
    retry: str = Field(min_length=1)


def observe(root: Path = ROOT) -> MergeCorrectness:
    """Read the declaration, validated at the boundary."""
    return from_document(
        MergeCorrectness,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: MergeCorrectness) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MergeCorrectness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "merge_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed MERGE declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "merge_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one set-based MERGE reconciles gold with the whole pinned snapshot"
    return enforce(announce(COMMAND, decision, "merge_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
