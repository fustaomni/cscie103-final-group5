# scripts/temporal_split.py
"""Enforce ML-003: the temporal split and baseline (E.13).

The declaration fixes how the model is evaluated (timeline, page 14): the data is split by time
and never shuffled, validation is the 4 weeks before test, test is the final 8 weeks and stays
untouched until the final run, the model is chosen on validation only, the baseline is seasonal
naive from the latest eligible day, and MAE is reported overall and by is_consumption beside the
baseline. A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "temporal_split"
POLICY = ROOT / "policies" / "runs" / "temporal_split"
ENTRYPOINT = "data.runs.temporal_split.deny"
DECLARATION = "contracts/temporal-split.toml"
COMMAND = "temporal-split:gate"


class TemporalSplit(Contract):
    """The committed declaration of how the model is split, chosen and compared."""

    CONTRACT_ID: ClassVar[str] = "temporal-split/v1"
    contract: Literal["temporal-split/v1"]
    split: str = Field(min_length=1)
    shuffle: str = Field(min_length=1)
    validation_weeks: int = Field(ge=1)
    test_weeks: int = Field(ge=1)
    test_period: str = Field(min_length=1)
    selection: str = Field(min_length=1)
    baseline: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    reported: str = Field(min_length=1)


def observe(root: Path = ROOT) -> TemporalSplit:
    """Read the declaration, validated at the boundary."""
    return from_document(
        TemporalSplit,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: TemporalSplit) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TemporalSplit, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "split_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed split declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "split_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the model is split by time and compared with a seasonal naive baseline on MAE"
    return enforce(announce(COMMAND, decision, "split_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
