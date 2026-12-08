# scripts/report_snapshot.py
"""Enforce PUB-002: report_published is the current snapshot of one committed batch (B.42).

The declaration fixes what report_published holds (timeline, page 8): only the latest committed
batch, verified before the commit, with its security state recorded apart; one publication_id per
snapshot, equal to its batch_id; origin_model_version NULL only on a NO_FORECAST row; and a UTC
session. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "report_snapshot"
POLICY = ROOT / "policies" / "runs" / "report_snapshot"
ENTRYPOINT = "data.runs.report_snapshot.deny"
DECLARATION = "contracts/report-snapshot.toml"
COMMAND = "report-snapshot:gate"


class ReportSnapshot(Contract):
    """The committed declaration of what report_published holds and how it is stamped."""

    CONTRACT_ID: ClassVar[str] = "report-snapshot/v1"
    contract: Literal["report-snapshot/v1"]
    holds: str = Field(min_length=1)
    verified: str = Field(min_length=1)
    security_state: str = Field(min_length=1)
    publication_id: str = Field(min_length=1)
    publications_per_snapshot: int
    null_model_version_only_for: str = Field(min_length=1)
    session_time_zone: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ReportSnapshot:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ReportSnapshot,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ReportSnapshot) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReportSnapshot, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "snapshot_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed snapshot declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "snapshot_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "report_published holds one verified, committed batch under one publication_id"
    return enforce(announce(COMMAND, decision, "snapshot_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
