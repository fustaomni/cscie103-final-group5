# scripts/snapshot_manifest.py
"""Enforce INT-004's pair: the cross-source snapshot manifest (F.30).

The declaration names where the manifest is written in the daily job, which table versions it
records, who reads through it and how, what the verifier checks, and what happens to a version
mismatch, a foreign snapshot and a stale publish (timeline, page 18). A change that loosens any
of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "snapshot_manifest"
POLICY = ROOT / "policies" / "runs" / "snapshot_manifest"
ENTRYPOINT = "data.runs.snapshot_manifest.deny"
DECLARATION = "contracts/snapshot-manifest.toml"
COMMAND = "snapshot-manifest:gate"


class SnapshotManifest(Contract):
    """The committed declaration of how one batch reads every source at one snapshot."""

    CONTRACT_ID: ClassVar[str] = "snapshot-manifest/v1"
    contract: Literal["snapshot-manifest/v1"]
    order: list[str] = Field(min_length=1)
    records: list[str] = Field(min_length=1)
    readers: list[str] = Field(min_length=1)
    read_mode: str = Field(min_length=1)
    verify_scope: str = Field(min_length=1)
    mismatch: str = Field(min_length=1)
    foreign_snapshot: str = Field(min_length=1)
    stale_publish: str = Field(min_length=1)


def observe(root: Path = ROOT) -> SnapshotManifest:
    """Read the declaration, validated at the boundary."""
    return from_document(
        SnapshotManifest,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: SnapshotManifest) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SnapshotManifest, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "manifest_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed snapshot-manifest declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "manifest_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one manifest per batch, read by version; a stale snapshot is never published"
    return enforce(announce(COMMAND, decision, "manifest_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
