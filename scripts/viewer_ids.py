# scripts/viewer_ids.py
"""Enforce BI-005: four independent publication and viewer IDs, never merged (D.29).

The declaration fixes how a batch is shown to viewers (timeline, page 21, N): four batch IDs are
kept apart (latest committed, last verified, currently queryable, viewer displayed); while a
batch is held nothing is served; under a security hold currently_queryable_id is NONE; viewer
currency is judged against currently_queryable_id; NONE shows UNAVAILABLE, never current or
verified; any security hold fails security acceptance whatever a cache shows; viewer evidence is
the schedule run history plus the session's publication_id; and a rollback is a new publication
with its own verification. A change that loosens any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "viewer_ids"
POLICY = ROOT / "policies" / "runs" / "viewer_ids"
ENTRYPOINT = "data.runs.viewer_ids.deny"
DECLARATION = "contracts/viewer-ids.toml"
COMMAND = "viewer-ids:gate"


class ViewerIds(Contract):
    """The committed declaration of the four publication and viewer IDs."""

    CONTRACT_ID: ClassVar[str] = "viewer-ids/v1"
    contract: Literal["viewer-ids/v1"]
    batch_ids: str = Field(min_length=1)
    held_batch: str = Field(min_length=1)
    queryable_under_hold: str = Field(min_length=1)
    viewer_currency: str = Field(min_length=1)
    none_status: str = Field(min_length=1)
    hold_acceptance: str = Field(min_length=1)
    viewer_evidence: str = Field(min_length=1)
    rollback: str = Field(min_length=1)


def observe(root: Path = ROOT) -> ViewerIds:
    """Read the declaration, validated at the boundary."""
    return from_document(
        ViewerIds,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: ViewerIds) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ViewerIds, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "viewer_ids_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed viewer-ID declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "viewer_ids_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "four publication and viewer IDs, never merged, judged per viewer"
    return enforce(announce(COMMAND, decision, "viewer_ids_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
