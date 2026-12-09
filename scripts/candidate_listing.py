# scripts/candidate_listing.py
"""Enforce ING-006's pair: the candidate listing is frozen once per run (B.19).

The declaration names how admit_files selects candidates: landing/incoming listed once at the
run's start, selected candidates equal to admitted plus rejected plus aliases, pending-recovery
payloads reconciled apart, late arrivals logged and left to the next run, each decision bound
to its contract revision, a migration adding a revalidation row, and an incomplete admission
never published (timeline, page 19, H). A change that loosens any of these is refused.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "candidate_listing"
POLICY = ROOT / "policies" / "runs" / "candidate_listing"
ENTRYPOINT = "data.runs.candidate_listing.deny"
LISTING = "contracts/candidate-listing.toml"
COMMAND = "candidate-listing:gate"


class CandidateListing(Contract):
    """The committed declaration of the frozen candidate listing."""

    CONTRACT_ID: ClassVar[str] = "candidate-listing/v1"
    contract: Literal["candidate-listing/v1"]
    listings_per_run: int
    listing_time: str = Field(min_length=1)
    candidates: list[str] = Field(min_length=1)
    pending_recovery: str = Field(min_length=1)
    late_arrivals: str = Field(min_length=1)
    decision_binding: str = Field(min_length=1)
    migration: str = Field(min_length=1)
    publish_when_incomplete: bool


def observe(root: Path = ROOT) -> CandidateListing:
    """Read the declaration, validated at the boundary."""
    return from_document(
        CandidateListing, tomllib.loads((root / LISTING).read_text(encoding="utf-8"))
    )


def judge(observed: CandidateListing) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CandidateListing, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "listing_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed candidate listing, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{LISTING} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "listing_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the candidate listing is frozen once per run and every candidate is decided"
    return enforce(announce(COMMAND, decision, "listing_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
