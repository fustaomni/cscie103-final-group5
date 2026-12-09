# scripts/numbered_materialization.py
"""Enforce ING-003's pair: numbered materialization and crash recovery (B.20).

The declaration names the row-number column, where the numbered copy is built and how it is
checked, where the final copy lands, the job's concurrency, when a payload counts as ingested,
what a retry compares and what it does with a mismatched copy (timeline, page 18). A change that
loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "numbered_materialization"
POLICY = ROOT / "policies" / "runs" / "numbered_materialization"
ENTRYPOINT = "data.runs.numbered_materialization.deny"
MATERIALIZATION = "contracts/numbered-materialization.toml"
COMMAND = "numbered-materialization:gate"


class NumberedMaterialization(Contract):
    """The committed declaration of how a payload is materialized and recovered."""

    CONTRACT_ID: ClassVar[str] = "numbered-materialization/v1"
    contract: Literal["numbered-materialization/v1"]
    row_number_column: str = Field(min_length=1)
    built_in: str = Field(min_length=1)
    copy_checks: list[str] = Field(min_length=1)
    final_path: str = Field(min_length=1)
    max_concurrent_runs: int
    ingested_when: str = Field(min_length=1)
    retry_compares: list[str] = Field(min_length=1)
    unlisted_mismatch: str = Field(min_length=1)
    listed_mismatch: str = Field(min_length=1)
    allow_overwrites: bool


def observe(root: Path = ROOT) -> NumberedMaterialization:
    """Read the declaration, validated at the boundary."""
    return from_document(
        NumberedMaterialization,
        tomllib.loads((root / MATERIALIZATION).read_text(encoding="utf-8")),
    )


def judge(observed: NumberedMaterialization) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, NumberedMaterialization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "materialization_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed materialization declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{MATERIALIZATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "materialization_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a payload is materialized once, checked, and recovered without overwriting"
    return enforce(announce(COMMAND, decision, "materialization_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
