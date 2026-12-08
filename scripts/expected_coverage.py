# scripts/expected_coverage.py
"""Enforce COV-001's pair: the expected-coverage profile is frozen and versioned (B.34).

The declaration names where the profile comes from, the training period once, the hours a local
day can have, how each row is dated, how rows may change and through which path, what happens to
a unit outside the profile and to one long absent, and that recomputing the past changes nothing
(timeline, page 8). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "expected_coverage"
POLICY = ROOT / "policies" / "runs" / "expected_coverage"
ENTRYPOINT = "data.runs.expected_coverage.deny"
COVERAGE = "contracts/expected-coverage.toml"
COMMAND = "expected-coverage:gate"


class ExpectedCoverage(Contract):
    """The committed declaration of the frozen expected-coverage profile."""

    CONTRACT_ID: ClassVar[str] = "expected-coverage/v1"
    contract: Literal["expected-coverage/v1"]
    built_from: str = Field(min_length=1)
    local_day_hours: list[int] = Field(min_length=1)
    effective_dating: list[str] = Field(min_length=1)
    row_changes: list[str] = Field(min_length=1)
    change_path: str = Field(min_length=1)
    unexpected_unit: str = Field(min_length=1)
    absent_review_days: int
    recompute_diff_rows: int


def observe(root: Path = ROOT) -> ExpectedCoverage:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ExpectedCoverage, tomllib.loads((root / COVERAGE).read_text(encoding="utf-8"))
    )


def judge(observed: ExpectedCoverage) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ExpectedCoverage, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coverage_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed expected-coverage profile, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{COVERAGE} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coverage_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the expected coverage is a frozen, versioned profile, changed only by a reviewed PR"
    return enforce(announce(COMMAND, decision, "coverage_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
