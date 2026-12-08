# scripts/result_equivalence.py
"""Enforce PUB-006: a published result is proven equal to its source, never assumed (B.44).

The declaration fixes how equality is proven: EXCEPT ALL in both directions over the business
columns only (key, values, status, lineage), with metadata checked apart; the fingerprint is a
fast diagnostic, never the proof, and keeps nulls and reads time in UTC. A change that loosens
any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "result_equivalence"
POLICY = ROOT / "policies" / "runs" / "result_equivalence"
ENTRYPOINT = "data.runs.result_equivalence.deny"
DECLARATION = "contracts/result-equivalence.toml"
COMMAND = "result-equivalence:gate"


class ResultEquivalence(Contract):
    """The committed declaration of how a published result is proven equal."""

    CONTRACT_ID: ClassVar[str] = "result-equivalence/v1"
    contract: Literal["result-equivalence/v1"]
    proof: str = Field(min_length=1)
    compared_columns: tuple[str, ...]
    metadata: str = Field(min_length=1)
    fingerprint: str = Field(min_length=1)
    fingerprint_nulls: str = Field(min_length=1)
    fingerprint_zone: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ResultEquivalence:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ResultEquivalence,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ResultEquivalence) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ResultEquivalence, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "equivalence_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed equivalence declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "equivalence_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "a published result is proven equal by EXCEPT ALL both ways on business columns"
    return enforce(announce(COMMAND, decision, "equivalence_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
