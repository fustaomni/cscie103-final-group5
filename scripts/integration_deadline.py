# scripts/integration_deadline.py
"""Enforce INT-009: the integration deadline and each artifact's provenance (F.32).

The declaration fixes when integration closes and what a run may use: the gate shuts at 19:00
America/New_York; the model version, scoring task and dashboard queries are each named before
it; a run records its commit, model version and query hashes; every artifact predates the run
that uses it; and an artifact that arrives late is first used by the next run. A change that
loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "integration_deadline"
POLICY = ROOT / "policies" / "runs" / "integration_deadline"
ENTRYPOINT = "data.runs.integration_deadline.deny"
DECLARATION = "contracts/integration-deadline.toml"
COMMAND = "integration-deadline:gate"


class IntegrationDeadline(Contract):
    """The committed declaration of the integration gate and what each run may use."""

    CONTRACT_ID: ClassVar[str] = "integration-deadline/v1"
    contract: Literal["integration-deadline/v1"]
    gate_time: str = Field(min_length=1)
    gate_zone: str = Field(min_length=1)
    required_artifacts: tuple[str, ...]
    run_record_stores: tuple[str, ...]
    artifact_cutoff: str = Field(min_length=1)
    late_artifact_used: str = Field(min_length=1)


def observe(root: Path = ROOT) -> IntegrationDeadline:
    """Read the declaration, validated at the boundary."""
    return from_document(
        IntegrationDeadline,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: IntegrationDeadline) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IntegrationDeadline, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "deadline_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed integration deadline, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "deadline_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "integration closes at 19:00 America/New_York on artifacts that predate the run"
    return enforce(announce(COMMAND, decision, "deadline_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
