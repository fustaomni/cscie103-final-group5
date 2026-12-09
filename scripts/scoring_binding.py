# scripts/scoring_binding.py
"""Enforce ML-006: the scoring model-version binding (E.16).

The declaration fixes how the daily batch-scoring task binds a forecast to its model (E.6,
timeline page 13): it loads the model through the Champion alias, never a pinned version; it
writes one forecast per target hour on the full grain; every forecast row carries batch_id,
model_version and run_id; it MERGEs, never overwrites; and a forecast for an already accepted
key is logged, not written. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "scoring_binding"
POLICY = ROOT / "policies" / "runs" / "scoring_binding"
ENTRYPOINT = "data.runs.scoring_binding.deny"
DECLARATION = "contracts/scoring-binding.toml"
COMMAND = "scoring-binding:gate"


class ScoringBinding(Contract):
    """The committed declaration of how batch scoring binds a forecast to its model."""

    CONTRACT_ID: ClassVar[str] = "scoring-binding/v1"
    contract: Literal["scoring-binding/v1"]
    model_alias: str = Field(min_length=1)
    grain: tuple[str, ...] = Field(min_length=1)
    lineage: tuple[str, ...] = Field(min_length=1)
    write_mode: str = Field(min_length=1)
    rejected_log: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ScoringBinding:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ScoringBinding,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ScoringBinding) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ScoringBinding, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "binding_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed scoring binding, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "binding_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "each forecast is bound to the Champion it was scored with"
    return enforce(announce(COMMAND, decision, "binding_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
