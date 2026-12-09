# scripts/record_identity.py
"""Enforce ING-004's pair: record identity, rescued data and keyed quarantine (B.21).

The declaration names what a record id is built from, where it is written and whether it is ever
recomputed, how bronze parses and rescues what it cannot parse, what happens to a batch holding
rescued data, and how violations and silver are keyed (timeline, page 18). A change that loosens
any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "record_identity"
POLICY = ROOT / "policies" / "runs" / "record_identity"
ENTRYPOINT = "data.runs.record_identity.deny"
DECLARATION = "contracts/record-identity.toml"
COMMAND = "record-identity:gate"


class RecordIdentity(Contract):
    """The committed declaration of how a record is identified, rescued and quarantined."""

    CONTRACT_ID: ClassVar[str] = "record-identity/v1"
    contract: Literal["record-identity/v1"]
    identity_parts: list[str] = Field(min_length=1)
    identity_written_in: str = Field(min_length=1)
    recomputed_downstream: bool
    parse_mode: str = Field(min_length=1)
    rescue_column: str = Field(min_length=1)
    rescued_batch: str = Field(min_length=1)
    quarantine_keys: list[str] = Field(min_length=1)
    quarantine_write: str = Field(min_length=1)
    silver_merge_key: str = Field(min_length=1)
    uses_txn_app_id: bool


def observe(root: Path = ROOT) -> RecordIdentity:
    """Read the declaration, validated at the boundary."""
    return from_document(
        RecordIdentity,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: RecordIdentity) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecordIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identity_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed record-identity declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one id per record from bronze on, rescued data stops its batch, violations keyed"
    return enforce(announce(COMMAND, decision, "identity_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
