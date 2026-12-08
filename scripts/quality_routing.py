# scripts/quality_routing.py
"""Enforce SLV-001's pair: quality routing and the integrity backstop (B.25).

The declaration names how many dispositions a rule has and where each is applied, what backs up
routing on silver and on row-filtered gold, what a row that escapes routing does to the run, and
what each run records (timeline, page 7). A change that loosens any of these is refused before
it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "quality_routing"
POLICY = ROOT / "policies" / "runs" / "quality_routing"
ENTRYPOINT = "data.runs.quality_routing.deny"
DECLARATION = "contracts/quality-routing.toml"
COMMAND = "quality-routing:gate"


class QualityRouting(Contract):
    """The committed declaration of how quality rules route and what backs them up."""

    CONTRACT_ID: ClassVar[str] = "quality-routing/v1"
    contract: Literal["quality-routing/v1"]
    dispositions_per_rule: int
    reject_file_point: str = Field(min_length=1)
    quarantine_point: str = Field(min_length=1)
    silver_backstop: list[str] = Field(min_length=1)
    gold_backstop: list[str] = Field(min_length=1)
    escaped_row: str = Field(min_length=1)
    recorded: list[str] = Field(min_length=1)


def observe(root: Path = ROOT) -> QualityRouting:
    """Read the declaration, validated at the boundary."""
    return from_document(
        QualityRouting,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: QualityRouting) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, QualityRouting, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "routing_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed quality-routing declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "routing_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "each rule routes once, and a row escaping routing fails the job"
    return enforce(announce(COMMAND, decision, "routing_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
