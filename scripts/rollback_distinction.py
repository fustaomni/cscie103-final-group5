# scripts/rollback_distinction.py
"""Enforce OPS-009's pair: code, data and model rollbacks are kept apart (F.40).

The declaration names the three rollbacks: a code rollback redeploys the previous release tag, a
data rollback restores silver to a retained prior version and lets the gold MERGE recompute gold,
and a model rollback moves the Champion alias back, affecting future scoring only; silver keeps
30 days of history, and the previous tag is tested against the current schema (timeline, page
11). A change that blurs any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "rollback_distinction"
POLICY = ROOT / "policies" / "runs" / "rollback_distinction"
ENTRYPOINT = "data.runs.rollback_distinction.deny"
ROLLBACKS = "contracts/rollback-distinction.toml"
COMMAND = "rollback-distinction:gate"


class RollbackDistinction(Contract):
    """The committed declaration of how each kind of rollback is performed."""

    CONTRACT_ID: ClassVar[str] = "rollback-distinction/v1"
    contract: Literal["rollback-distinction/v1"]
    rollbacks: list[str] = Field(min_length=1)
    code_rollback: str = Field(min_length=1)
    data_rollback: str = Field(min_length=1)
    model_rollback: str = Field(min_length=1)
    model_rollback_scope: str = Field(min_length=1)
    retention_days: int
    compatibility_test: str = Field(min_length=1)


def observe(root: Path = ROOT) -> RollbackDistinction:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RollbackDistinction, tomllib.loads((root / ROLLBACKS).read_text(encoding="utf-8"))
    )


def judge(observed: RollbackDistinction) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RollbackDistinction, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rollbacks_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed rollback declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{ROLLBACKS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rollbacks_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "code, data and model rollbacks are kept apart"
    return enforce(announce(COMMAND, decision, "rollbacks_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
