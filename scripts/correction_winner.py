# scripts/correction_winner.py
"""Enforce SLV-005's pair: the as-of correction winner (B.29).

The declaration names how one identity's winner is chosen: the highest data_block_id, every
row conflicted when one block disagrees, late rows never overwriting a newer winner,
corrections replacing the value they correct, as-of reads choosing among blocks at or before
their cutoff, and a MERGE that updates only for a newer block. A change that loosens any of
these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "correction_winner"
POLICY = ROOT / "policies" / "runs" / "correction_winner"
ENTRYPOINT = "data.runs.correction_winner.deny"
DECLARATION = "contracts/correction-winner.toml"
COMMAND = "correction-winner:gate"


class CorrectionWinner(Contract):
    """The committed declaration of how one identity's as-of winner is chosen."""

    CONTRACT_ID: ClassVar[str] = "correction-winner/v2"
    contract: Literal["correction-winner/v2"]
    winner: str = Field(min_length=1)
    same_block: str = Field(min_length=1)
    late_rows: str = Field(min_length=1)
    correction: str = Field(min_length=1)
    as_of: str = Field(min_length=1)
    apply: str = Field(min_length=1)


def observe(root: Path = ROOT) -> CorrectionWinner:
    """Read the declaration, validated at the boundary."""
    return from_document(
        CorrectionWinner,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: CorrectionWinner) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CorrectionWinner, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "winner_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed correction-winner declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "winner_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "highest data_block_id wins, corrections replace, as-of reads are reproducible"
    return enforce(announce(COMMAND, decision, "winner_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
