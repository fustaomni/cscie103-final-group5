# scripts/run_coordination.py
"""Enforce INT-008's pair: runs share the Free Edition quota by declared coordination (F.34).

The declaration names the job-task limit, 5, each job's concurrency, 1 run plus queueing, when
heavy runs must end, 20:30 ET, the statuses a held or stopped run reports, DELAYED and
QUOTA_BLOCKED, and what priority means, an operating policy, never preemption (timeline, page 4,
rule 12). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "run_coordination"
POLICY = ROOT / "policies" / "runs" / "run_coordination"
ENTRYPOINT = "data.runs.run_coordination.deny"
COORDINATION = "contracts/run-coordination.toml"
COMMAND = "run-coordination:gate"


class RunCoordination(Contract):
    """The committed declaration of how jobs share the Free Edition compute quota."""

    CONTRACT_ID: ClassVar[str] = "run-coordination/v1"
    contract: Literal["run-coordination/v1"]
    job_task_limit: int
    max_concurrent_runs: int
    queueing: str = Field(min_length=1)
    heavy_runs_end: str = Field(pattern=r"^[0-2][0-9]:[0-5][0-9]$")
    statuses: list[str] = Field(min_length=1)
    priority: str = Field(min_length=1)


def observe(root: Path = ROOT) -> RunCoordination:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RunCoordination, tomllib.loads((root / COORDINATION).read_text(encoding="utf-8"))
    )


def judge(observed: RunCoordination) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunCoordination, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coordination_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed run coordination, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{COORDINATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coordination_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every job shares the quota with 1 concurrent run, queueing and heavy slots by 20:30"
    return enforce(announce(COMMAND, decision, "coordination_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
