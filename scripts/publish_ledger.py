# scripts/publish_ledger.py
"""Enforce PUB-005: one ledger row per publication, repaired and probed after a fault (B.46).

The declaration fixes how the publish ledger behaves (timeline, pages 8, 9 and 11): at most one
authoritative row per publication_id; the publish task writes it as PUBLISHED and NOT_PROBED
right after the commit; a run first inserts a row a crash left missing and probes any NOT_PROBED
batch before new work; a published batch is never published again; a failed probe leaves it
PUBLISHED on SECURITY_HOLD, a failed refresh PUBLISHED and REFRESH_INCOMPLETE. A change that
loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "publish_ledger"
POLICY = ROOT / "policies" / "runs" / "publish_ledger"
ENTRYPOINT = "data.runs.publish_ledger.deny"
DECLARATION = "contracts/publish-ledger.toml"
COMMAND = "publish-ledger:gate"


class PublishLedger(Contract):
    """The committed declaration of the publish ledger and its fault recovery."""

    CONTRACT_ID: ClassVar[str] = "publish-ledger/v1"
    contract: Literal["publish-ledger/v1"]
    authority: str = Field(min_length=1)
    first_state: str = Field(min_length=1)
    missing_row: str = Field(min_length=1)
    unprobed: str = Field(min_length=1)
    republish: str = Field(min_length=1)
    failed_probe: str = Field(min_length=1)
    failed_refresh: str = Field(min_length=1)


def observe(root: Path = ROOT) -> PublishLedger:
    """Read the declaration, validated at the boundary."""
    return from_document(
        PublishLedger,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: PublishLedger) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, PublishLedger, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "ledger_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed ledger declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "ledger_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "one ledger row per publication, repaired and probed before new work"
    return enforce(announce(COMMAND, decision, "ledger_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
