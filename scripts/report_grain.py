# scripts/report_grain.py
"""Enforce PUB-001: the full outer reporting grain and its statuses (B.41).

The declaration fixes how report_published is built (timeline, pages 8, 10 and 12): the gold
fact FULL OUTER JOIN the predictions on the observation key only; every row carries one of
MATCHED, PENDING_ACTUAL and NO_FORECAST; an error is reported only on MATCHED rows; and a
snapshot holds exactly one publication_id. A change that loosens any of these is refused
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
SUBJECT = "report_grain"
POLICY = ROOT / "policies" / "runs" / "report_grain"
ENTRYPOINT = "data.runs.report_grain.deny"
DECLARATION = "contracts/report-grain.toml"
COMMAND = "report-grain:gate"


class ReportGrain(Contract):
    """The committed declaration of how report_published joins and labels its rows."""

    CONTRACT_ID: ClassVar[str] = "report-grain/v1"
    contract: Literal["report-grain/v1"]
    join: str = Field(min_length=1)
    key: tuple[str, ...] = Field(min_length=1)
    statuses: tuple[str, ...] = Field(min_length=1)
    error_on: str = Field(min_length=1)
    publications_per_snapshot: int


def observe(root: Path = ROOT) -> ReportGrain:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ReportGrain,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ReportGrain) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReportGrain, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "grain_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed reporting grain, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "grain_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "report_published keeps every actual and every forecast, each with its status"
    return enforce(announce(COMMAND, decision, "grain_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
