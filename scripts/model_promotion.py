# scripts/model_promotion.py
"""Enforce ML-005: the promotion contract (E.15).

The declaration fixes how a Challenger replaces the Champion (timeline, pages 13-14): it is
judged on the validation period, never the test; it passes every check, beating the seasonal
naive baseline and the Champion by the declared margin; the test period only reports the
selected model; the Champion alias moves only through the promotion task; and each decision
is logged. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "model_promotion"
POLICY = ROOT / "policies" / "runs" / "model_promotion"
ENTRYPOINT = "data.runs.model_promotion.deny"
DECLARATION = "contracts/model-promotion.toml"
COMMAND = "model-promotion:gate"


class ModelPromotion(Contract):
    """The committed declaration of how a Challenger replaces the Champion."""

    CONTRACT_ID: ClassVar[str] = "model-promotion/v1"
    contract: Literal["model-promotion/v1"]
    judged_on: str = Field(min_length=1)
    checks: tuple[str, ...] = Field(min_length=1)
    margin_percent: int
    test_role: str = Field(min_length=1)
    alias_mover: str = Field(min_length=1)
    decision_log: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ModelPromotion:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ModelPromotion,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ModelPromotion) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelPromotion, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "promotion_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed promotion declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "promotion_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a Challenger replaces the Champion only on validation evidence"
    return enforce(announce(COMMAND, decision, "promotion_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
