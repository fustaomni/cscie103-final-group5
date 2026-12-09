# scripts/storage_layout.py
"""Enforce ING-007's pair: staging, monitored and checkpoint paths stay exclusive (B.24).

The arrival trigger watches landing/incoming, rejected files go to rejected, staging, monitored
and checkpoints are separate Volumes held only by the pipeline principal, only the daily job
references the production monitored path, and tests use the CI catalog. A declaration breaking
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
SUBJECT = "storage_layout"
POLICY = ROOT / "policies" / "runs" / "storage_layout"
ENTRYPOINT = "data.runs.storage_layout.deny"
LAYOUT = "contracts/storage-layout.toml"
COMMAND = "storage-layout:gate"


class StorageLayout(Contract):
    """The committed storage layout and who may hold or reference it."""

    CONTRACT_ID: ClassVar[str] = "storage-layout/v1"
    contract: Literal["storage-layout/v1"]
    watched: str = Field(min_length=1)
    admitted_to: str = Field(min_length=1)
    rejected_to: str = Field(min_length=1)
    volumes: list[str]
    holders: list[str]
    production_references: list[str]
    test_catalog: str = Field(min_length=1)


class StorageLayoutCheck(Contract):
    """The layout declaration, as the policy reads it."""

    watched: str
    admitted_to: str
    rejected_to: str
    volumes: list[str]
    holders: list[str]
    production_references: list[str]
    test_catalog: str


def observe(root: Path = ROOT) -> StorageLayoutCheck:
    """Read the declaration, validated at the boundary."""
    declared = from_document(
        StorageLayout, tomllib.loads((root / LAYOUT).read_text(encoding="utf-8"))
    )
    return StorageLayoutCheck(
        watched=declared.watched,
        admitted_to=declared.admitted_to,
        rejected_to=declared.rejected_to,
        volumes=declared.volumes,
        holders=declared.holders,
        production_references=declared.production_references,
        test_catalog=declared.test_catalog,
    )


def judge(observed: StorageLayoutCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StorageLayoutCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "layout_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the layout declaration, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{LAYOUT} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "layout_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the staging, monitored and checkpoint paths are exclusive to the pipeline"
    return enforce(announce(COMMAND, decision, "layout_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
