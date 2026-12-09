# scripts/row_statuses.py
"""Enforce BI-002: every report_published row carries one of three statuses (D.26).

The declaration fixes how reporting rows are judged (timeline, pages 10 and 12): each row is
MATCHED, PENDING_ACTUAL or NO_FORECAST; the error is computed only on MATCHED rows; no grain key
repeats; every prediction and every actual is kept; energy totals equal the fact totals; and the
statuses are checked as both regional test users. A change that loosens any of these is refused
before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "row_statuses"
POLICY = ROOT / "policies" / "runs" / "row_statuses"
ENTRYPOINT = "data.runs.row_statuses.deny"
DECLARATION = "contracts/row-statuses.toml"
COMMAND = "row-statuses:gate"


class RowStatuses(Contract):
    """The committed declaration of how every report_published row is statused and scored."""

    CONTRACT_ID: ClassVar[str] = "row-statuses/v1"
    contract: Literal["row-statuses/v1"]
    statuses: list[str] = Field(min_length=1)
    error_on: str = Field(min_length=1)
    duplicate_grain_keys: int
    predictions_kept: str = Field(min_length=1)
    actuals_kept: str = Field(min_length=1)
    energy_totals: str = Field(min_length=1)
    checked_as: list[str] = Field(min_length=1)


def observe(root: Path = ROOT) -> RowStatuses:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RowStatuses,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: RowStatuses) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RowStatuses, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "statuses_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed row-status declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "statuses_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every report_published row carries one of three statuses, scored only if MATCHED"
    return enforce(announce(COMMAND, decision, "statuses_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
