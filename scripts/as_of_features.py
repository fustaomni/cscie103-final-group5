# scripts/as_of_features.py
"""Enforce ML-002: as-of feature snapshots rebuilt from bronze (E.12).

The declaration names where historical features come from (append-only bronze, never latest-wins
silver), which rows are eligible (data_block_id at or before the forecast's feature cutoff, per
source), which row wins per key (the highest eligible block), and how a batch's snapshot is kept
(written once, keyed by manifest_id) (timeline, page 14). A change that loosens any of these is
refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "as_of_features"
POLICY = ROOT / "policies" / "runs" / "as_of_features"
ENTRYPOINT = "data.runs.as_of_features.deny"
DECLARATION = "contracts/as-of-features.toml"
COMMAND = "as-of-features:gate"


class AsOfFeatures(Contract):
    """The committed declaration of how historical features are rebuilt."""

    CONTRACT_ID: ClassVar[str] = "as-of-features/v1"
    contract: Literal["as-of-features/v1"]
    source_layer: str = Field(min_length=1)
    eligible_rows: str = Field(min_length=1)
    winner: str = Field(min_length=1)
    snapshot: str = Field(min_length=1)
    silver_use: str = Field(min_length=1)
    block_check: str = Field(min_length=1)


def observe(root: Path = ROOT) -> AsOfFeatures:
    """Read the declaration, validated at the boundary."""
    return from_document(
        AsOfFeatures,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: AsOfFeatures) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AsOfFeatures, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "features_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed as-of feature declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "features_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "features as of the cutoff, from bronze, never from latest-wins silver"
    return enforce(announce(COMMAND, decision, "features_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
