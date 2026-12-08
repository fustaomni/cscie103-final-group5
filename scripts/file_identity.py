# scripts/file_identity.py
"""Enforce ING-001's pair: an Enefit file is identified by its content, never its path (B.17).

The declaration names the identity every payload carries, its source and content SHA-256, the
four states a file moves through, VALIDATED > ADMITTED > MATERIALIZED > INGESTED, that a second
path with identical bytes is an alias expecting no rows, that changed bytes at a known path are
rejected, and that a materialized copy is never overwritten (timeline, page 18 A). The ingestion
code reads this declaration, so a change that loosens it is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "file_identity"
POLICY = ROOT / "policies" / "runs" / "file_identity"
ENTRYPOINT = "data.runs.file_identity.deny"
IDENTITY = "contracts/file-identity.toml"
COMMAND = "file-identity:gate"


class FileIdentity(Contract):
    """The committed declaration of how an Enefit file is identified on its way to bronze."""

    CONTRACT_ID: ClassVar[str] = "file-identity/v1"
    contract: Literal["file-identity/v1"]
    identity: list[str] = Field(min_length=1)
    states: list[str] = Field(min_length=1)
    alias_expected_rows: int
    replaced: str = Field(min_length=1)
    allow_overwrites: bool


def observe(root: Path = ROOT) -> FileIdentity:
    """Read the declaration, validated at the boundary."""
    return from_document(FileIdentity, tomllib.loads((root / IDENTITY).read_text(encoding="utf-8")))


def judge(observed: FileIdentity) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FileIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identity_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed file identity, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{IDENTITY} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every Enefit file is identified by its source and content SHA-256"
    return enforce(announce(COMMAND, decision, "identity_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
