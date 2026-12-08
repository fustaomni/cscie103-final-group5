# scripts/daily_completeness.py
"""Enforce COV-002's pair: the daily completeness state (B.35).

The declaration names the table's grain and fields, where the expected count comes from, the
states a missing slot can take and the cutoff between LATE and MISSING, the statuses a day can
take, and when a day is COMPLETE or FAILED (timeline, page 8). A change that loosens any of
these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "daily_completeness"
POLICY = ROOT / "policies" / "runs" / "daily_completeness"
ENTRYPOINT = "data.runs.daily_completeness.deny"
COMPLETENESS = "contracts/daily-completeness.toml"
COMMAND = "daily-completeness:gate"


class DailyCompleteness(Contract):
    """The committed declaration of the daily completeness state."""

    CONTRACT_ID: ClassVar[str] = "daily-completeness/v1"
    contract: Literal["daily-completeness/v1"]
    grain: str = Field(min_length=1)
    row_fields: list[str] = Field(min_length=1)
    expected_from: str = Field(min_length=1)
    missing_slot_states: list[str] = Field(min_length=1)
    late_cutoff_days: int
    statuses: list[str] = Field(min_length=1)
    complete_when: str = Field(min_length=1)
    failed_when: str = Field(min_length=1)


def observe(root: Path = ROOT) -> DailyCompleteness:
    """Read the declaration, validated at the boundary."""
    return from_document(
        DailyCompleteness, tomllib.loads((root / COMPLETENESS).read_text(encoding="utf-8"))
    )


def judge(observed: DailyCompleteness) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DailyCompleteness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "completeness_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed daily completeness declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{COMPLETENESS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "completeness_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "each business date is judged complete against the frozen profile"
    return enforce(announce(COMMAND, decision, "completeness_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
