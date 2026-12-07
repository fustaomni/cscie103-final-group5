# scripts/matched_evaluation.py
"""Enforce ML-008: matched-only unbiased evaluation (E.18).

The declaration fixes how a forecast is scored (timeline, page 13): the prediction joins its
actual on the full grain, county x is_business x product_type x is_consumption x target hour;
each prediction matches at most one actual; MAE is scored on matched pairs only; and a forecast
without a revealed actual is counted as PENDING, never scored as zero error. A change that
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
SUBJECT = "matched_evaluation"
POLICY = ROOT / "policies" / "runs" / "matched_evaluation"
ENTRYPOINT = "data.runs.matched_evaluation.deny"
DECLARATION = "contracts/matched-evaluation.toml"
COMMAND = "matched-evaluation:gate"


class MatchedEvaluation(Contract):
    """The committed declaration of how a forecast is scored against its actual."""

    CONTRACT_ID: ClassVar[str] = "matched-evaluation/v1"
    contract: Literal["matched-evaluation/v1"]
    grain: tuple[str, ...] = Field(min_length=1)
    actuals_per_prediction: int
    scored_on: str = Field(min_length=1)
    unmatched: str = Field(min_length=1)


def observe(root: Path = ROOT) -> MatchedEvaluation:
    """Read the declaration, validated at the boundary."""
    return from_document(
        MatchedEvaluation,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: MatchedEvaluation) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MatchedEvaluation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evaluation_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed matched evaluation, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evaluation_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "only matched pairs are scored, each prediction against one actual"
    return enforce(announce(COMMAND, decision, "evaluation_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
