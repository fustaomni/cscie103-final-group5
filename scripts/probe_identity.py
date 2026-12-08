# scripts/probe_identity.py
"""Enforce SEC-005: the post-publish probe proves each region sees only its own rows (D.20).

The declaration fixes how the probe behaves (timeline, pages 7, 9 and 12): it runs right after
the publish commit and before reconcile_run; each region's probe runs as its own service
principal; both run the same publication_id, county, COUNT(*) query; the Harju probe sees only
Harju and the other only the rest; each probe's counts equal the staged counts for its group;
a failed probe revokes SELECT from both groups and records SECURITY_HOLD; and a pending manual
check is never reported verified. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "probe_identity"
POLICY = ROOT / "policies" / "runs" / "probe_identity"
ENTRYPOINT = "data.runs.probe_identity.deny"
DECLARATION = "contracts/probe-identity.toml"
COMMAND = "probe-identity:gate"


class ProbeIdentity(Contract):
    """The committed declaration of the post-publish probe and its identities."""

    CONTRACT_ID: ClassVar[str] = "probe-identity/v1"
    contract: Literal["probe-identity/v1"]
    timing: str = Field(min_length=1)
    identity: str = Field(min_length=1)
    query: str = Field(min_length=1)
    isolation: str = Field(min_length=1)
    counts: str = Field(min_length=1)
    on_failure: str = Field(min_length=1)
    pending_manual: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ProbeIdentity:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ProbeIdentity,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ProbeIdentity) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ProbeIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "probe_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed probe declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "probe_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "each region's probe sees only its own rows, or the batch is held"
    return enforce(announce(COMMAND, decision, "probe_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
