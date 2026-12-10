# scripts/source_approval.py
"""Every Enefit source is approved before ingestion code (C.16, SRC-001 to SRC-007).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is each source's approval
from contracts/source-approvals.toml and the sources an ingestion change touches.
source-approval/v2 validates the shape; runs.source_approval decides.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract, from_document
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "source_approval"
POLICY = ROOT / "policies" / "runs" / "source_approval"
ENTRYPOINT = "data.runs.source_approval.deny"
APPROVALS = "contracts/source-approvals.toml"
SOURCES = (
    "train",
    "client",
    "electricity_prices",
    "gas_prices",
    "forecast_weather",
    "historical_weather",
    "weather_station_to_county_mapping",
)


class Approval(Contract):
    """One source's approval: its profile, its schema hash and its lifecycle state (ING-010)."""

    source: str
    profile: str
    schema_hash: str
    state: Literal["UNPROFILED", "PROFILED", "APPROVED", "REVOKED"]


class Approvals(Contract):
    """source-approvals/v2: contracts/source-approvals.toml."""

    CONTRACT_ID: ClassVar[str] = "source-approvals/v2"
    contract: Literal["source-approvals/v2"] = "source-approvals/v2"
    approvals: tuple[Approval, ...]


class SourceApproval(Contract):
    """source-approval/v2: the seven sources, their approvals and what a change touches."""

    CONTRACT_ID: ClassVar[str] = "source-approval/v2"
    contract: Literal["source-approval/v2"] = "source-approval/v2"
    expected: tuple[str, ...]
    approvals: tuple[Approval, ...]
    touched: tuple[str, ...]
    # F.194: set only by the run check, where staging nothing is itself a refusal.
    at_run: bool = False


def observe(touched: tuple[str, ...], root: Path = ROOT, *, at_run: bool = False) -> SourceApproval:
    """The committed approvals, validated at the boundary, beside the sources touched."""
    text = (root / APPROVALS).read_text(encoding="utf-8")
    declared = from_document(Approvals, tomllib.loads(text))
    return SourceApproval(
        expected=SOURCES, approvals=declared.approvals, touched=touched, at_run=at_run
    )


def judge(observed: SourceApproval) -> tuple[Decision, str]:
    """runs.source_approval's decision over the observed change."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
