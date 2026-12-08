# scripts/atomic_publish.py
"""Enforce PUB-004: one atomic commit publishes the report; a retry changes nothing (B.45).

The declaration fixes how report_published changes: in ONE atomic Delta commit, only after a
re-check just before it finds every bound input unchanged; primarily CREATE OR REPLACE TABLE AS
SELECT from report_staging, with a MERGE on the grain key as the fallback; never DROP then CREATE
and never a filter removal; and a retry of the same publication is a no-op. A change that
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
SUBJECT = "atomic_publish"
POLICY = ROOT / "policies" / "runs" / "atomic_publish"
ENTRYPOINT = "data.runs.atomic_publish.deny"
DECLARATION = "contracts/atomic-publish.toml"
COMMAND = "atomic-publish:gate"


class AtomicPublish(Contract):
    """The committed declaration of how report_published changes and is retried."""

    CONTRACT_ID: ClassVar[str] = "atomic-publish/v1"
    contract: Literal["atomic-publish/v1"]
    commit: str = Field(min_length=1)
    recheck: str = Field(min_length=1)
    primary: str = Field(min_length=1)
    fallback: str = Field(min_length=1)
    forbidden: tuple[str, ...]
    retry: str = Field(min_length=1)


def observe(root: Path = ROOT) -> AtomicPublish:
    """Read the declaration, validated at the boundary."""
    return from_document(
        AtomicPublish,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: AtomicPublish) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AtomicPublish, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "publish_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed publish declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "publish_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "report_published changes in one atomic commit, and a retry changes nothing"
    return enforce(announce(COMMAND, decision, "publish_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
