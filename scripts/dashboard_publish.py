# scripts/dashboard_publish.py
"""Enforce BI-003's pair: the dashboard publishes with individual data permissions (D.27).

The dashboard publishes with individual data permissions, keeps a viewer's cache at most 24
hours, refreshes as the job identity, shows query_executed_at on its freshness tile, and is
checked under both test users. A declaration breaking any of these is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "dashboard_publish"
POLICY = ROOT / "policies" / "runs" / "dashboard_publish"
ENTRYPOINT = "data.runs.dashboard_publish.deny"
PUBLISH = "contracts/dashboard-publish.toml"
COMMAND = "dashboard-publish:gate"


class DashboardPublish(Contract):
    """The committed publish declaration of the dashboard."""

    CONTRACT_ID: ClassVar[str] = "dashboard-publish/v1"
    contract: Literal["dashboard-publish/v1"]
    data_permissions: str = Field(min_length=1)
    cache_hours: int = Field(ge=0, strict=True)
    refresh_identity: str = Field(min_length=1)
    tile_fields: list[str]
    checked_users: list[str]


class DashboardPublishCheck(Contract):
    """The publish declaration, as the policy reads it."""

    data_permissions: str
    cache_hours: int
    refresh_identity: str
    tile_fields: list[str]
    checked_users: list[str]


def observe(root: Path = ROOT) -> DashboardPublishCheck:
    """Read the declaration, validated at the boundary."""
    declared = from_document(
        DashboardPublish, tomllib.loads((root / PUBLISH).read_text(encoding="utf-8"))
    )
    return DashboardPublishCheck(
        data_permissions=declared.data_permissions,
        cache_hours=declared.cache_hours,
        refresh_identity=declared.refresh_identity,
        tile_fields=declared.tile_fields,
        checked_users=declared.checked_users,
    )


def judge(observed: DashboardPublishCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DashboardPublishCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "publish_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the publish declaration, refusing one that cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{PUBLISH} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "publish_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the dashboard publishes with individual permissions and a bounded cache"
    return enforce(announce(COMMAND, decision, "publish_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
