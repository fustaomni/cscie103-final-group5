# scripts/refresh_runs.py
"""Enforce BI-004's pair: the dashboard refreshes daily, proven by unattended runs (D.28).

The declaration names how many unattended scheduled runs prove the daily refresh, three, the
trigger each must carry, PERIODIC, where the dashboard task sits in the daily job, LAST, what an
upstream failure does, no refresh, and what the tile shows then, the last good batch (timeline,
page 12). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "refresh_runs"
POLICY = ROOT / "policies" / "runs" / "refresh_runs"
ENTRYPOINT = "data.runs.refresh_runs.deny"
REFRESH = "contracts/refresh-runs.toml"
COMMAND = "refresh-runs:gate"


class RefreshRuns(Contract):
    """The committed declaration of how the dashboard's daily refresh is proven unattended."""

    CONTRACT_ID: ClassVar[str] = "refresh-runs/v1"
    contract: Literal["refresh-runs/v1"]
    unattended_runs: int
    trigger: str = Field(min_length=1)
    dashboard_task: str = Field(min_length=1)
    upstream_failure: str = Field(min_length=1)
    tile_on_failure: str = Field(min_length=1)


def observe(root: Path = ROOT) -> RefreshRuns:
    """Read the declaration, validated at the boundary."""
    return from_document(RefreshRuns, tomllib.loads((root / REFRESH).read_text(encoding="utf-8")))


def judge(observed: RefreshRuns) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RefreshRuns, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "refresh_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed refresh declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{REFRESH} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "refresh_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the daily refresh is proven by three unattended periodic runs"
    return enforce(announce(COMMAND, decision, "refresh_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
