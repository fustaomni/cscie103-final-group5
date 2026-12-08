# scripts/shared_evidence.py
"""Enforce SEC-008: shared evidence is an allowlist, never a copy of an operational table (D.23).

The declaration fixes how security evidence is exported (timeline, pages 15 and 20): the
exporter writes only the allowlisted fields; every other field is dropped; raw probe rows and
per-county counts stay at the restricted level; no county identifier or value reaches the shared
level; each result is shared as a salted SHA-256 commitment; an authorized reviewer recomputes
it from the statement_id; and the shared file's schema differs from the allowlist by nothing.
A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "shared_evidence"
POLICY = ROOT / "policies" / "runs" / "shared_evidence"
ENTRYPOINT = "data.runs.shared_evidence.deny"
DECLARATION = "contracts/shared-evidence.toml"
COMMAND = "shared-evidence:gate"


class SharedEvidence(Contract):
    """The committed declaration of what the shared evidence level may hold."""

    CONTRACT_ID: ClassVar[str] = "shared-evidence/v1"
    contract: Literal["shared-evidence/v1"]
    export_mode: str = Field(min_length=1)
    other_fields: str = Field(min_length=1)
    raw_probe: str = Field(min_length=1)
    county_values: str = Field(min_length=1)
    commitment: str = Field(min_length=1)
    recompute: str = Field(min_length=1)
    schema_diff: str = Field(min_length=1)


def observe(root: Path = ROOT) -> SharedEvidence:
    """Read the declaration, validated at the boundary."""
    return from_document(
        SharedEvidence,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: SharedEvidence) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SharedEvidence, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evidence_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed evidence declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "shared evidence holds only the allowlisted fields and salted commitments"
    return enforce(announce(COMMAND, decision, "evidence_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
