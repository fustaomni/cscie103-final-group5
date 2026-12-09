# scripts/gold_robustness.py
"""Enforce GLD-005: gold robustness and replays (B.40).

The declaration fixes how gold behaves under re-runs and replays (timeline, page 8): a re-run of
day N gives the same row counts, day N+1 adds only new rows, duplicate input rows are dropped on
the business key, a changed replay updates gold with no duplicate keys, the gold MERGE run twice
leaves gold unchanged, mergeSchema is off and an undeclared new column fails bronze, corrections
replayed in either file order give identical silver, and a same-block tie is quarantined. A
change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "gold_robustness"
POLICY = ROOT / "policies" / "runs" / "gold_robustness"
ENTRYPOINT = "data.runs.gold_robustness.deny"
DECLARATION = "contracts/gold-robustness.toml"
COMMAND = "gold-robustness:gate"


class GoldRobustness(Contract):
    """The committed declaration of how gold behaves under re-runs and replays."""

    CONTRACT_ID: ClassVar[str] = "gold-robustness/v1"
    contract: Literal["gold-robustness/v1"]
    rerun_same_day: str = Field(min_length=1)
    next_day: str = Field(min_length=1)
    duplicate_input: str = Field(min_length=1)
    changed_replay: str = Field(min_length=1)
    merge_twice: str = Field(min_length=1)
    merge_schema: str = Field(min_length=1)
    undeclared_column: str = Field(min_length=1)
    correction_order: str = Field(min_length=1)
    same_block_tie: str = Field(min_length=1)


def observe(root: Path = ROOT) -> GoldRobustness:
    """Read the declaration, validated at the boundary."""
    return from_document(
        GoldRobustness,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: GoldRobustness) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GoldRobustness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "robustness_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed robustness declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "robustness_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "gold survives re-runs and replays with no duplicate and no lost row"
    return enforce(announce(COMMAND, decision, "robustness_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
