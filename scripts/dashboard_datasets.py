# scripts/dashboard_datasets.py
"""Enforce BI-001: every dashboard dataset reads report_published through saved SQL (D.19).

The declaration fixes how the dashboard reads (timeline, page 12): every dataset is a saved
SQL query with explicit columns that reads only report_published, takes date and county as
parameters and shows batch_id and model_version; forecasts come only from the daily scoring
task; and the dashboard has exactly six named charts. A change that loosens any of these is
refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "dashboard_datasets"
POLICY = ROOT / "policies" / "runs" / "dashboard_datasets"
ENTRYPOINT = "data.runs.dashboard_datasets.deny"
DECLARATION = "contracts/dashboard-datasets.toml"
COMMAND = "dashboard-datasets:gate"


class DashboardDatasets(Contract):
    """The committed declaration of how every dashboard dataset reads and what it shows."""

    CONTRACT_ID: ClassVar[str] = "dashboard-datasets/v1"
    contract: Literal["dashboard-datasets/v1"]
    reads: str = Field(min_length=1)
    queries: str = Field(min_length=1)
    columns: str = Field(min_length=1)
    parameters: list[str] = Field(min_length=1)
    shows: list[str] = Field(min_length=1)
    forecasts_from: str = Field(min_length=1)
    charts: int


def observe(root: Path = ROOT) -> DashboardDatasets:
    """Read the declaration, validated at the boundary."""
    return from_document(
        DashboardDatasets,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: DashboardDatasets) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DashboardDatasets, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "datasets_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed dataset declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "datasets_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "every dataset reads report_published through saved, parameterized SQL"
    return enforce(announce(COMMAND, decision, "datasets_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
