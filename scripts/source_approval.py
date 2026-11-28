# scripts/source_approval.py
"""Every Enefit source is approved before ingestion code (C.16, SRC-001 to SRC-007).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is each source's approval
from contracts/source-approvals.toml and the sources an ingestion change touches.
source-approval/v1 validates the shape; runs.source_approval decides.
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
    """One source's approval: its profile, its schema hash and whether it is approved."""

    source: str
    profile: str
    schema_hash: str
    approved: bool


class Approvals(Contract):
    """source-approvals/v1: contracts/source-approvals.toml."""

    CONTRACT_ID: ClassVar[str] = "source-approvals/v1"
    contract: Literal["source-approvals/v1"] = "source-approvals/v1"
    approvals: tuple[Approval, ...]


class SourceApproval(Contract):
    """source-approval/v1: the seven sources, their approvals and what a change touches."""

    CONTRACT_ID: ClassVar[str] = "source-approval/v1"
    contract: Literal["source-approval/v1"] = "source-approval/v1"
    expected: tuple[str, ...]
    approvals: tuple[Approval, ...]
    touched: tuple[str, ...]


def observe(touched: tuple[str, ...], root: Path = ROOT) -> SourceApproval:
    """The committed approvals, validated at the boundary, beside the sources touched."""
    text = (root / APPROVALS).read_text(encoding="utf-8")
    declared = from_document(Approvals, tomllib.loads(text))
    return SourceApproval(expected=SOURCES, approvals=declared.approvals, touched=touched)


def judge(observed: SourceApproval) -> tuple[Decision, str]:
    """runs.source_approval's decision over the observed change."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
