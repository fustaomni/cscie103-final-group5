# scripts/skeleton_gate.py
"""The walking skeleton is gated before its run (F.21, INT-001).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the checks
contracts/skeleton-acceptance.toml declares, the contract contracts/skeleton-gate.toml says
governs each, and every id contracts/load-bearing-order.toml registers. skeleton-gate/v1
validates the shape; runs.skeleton_gate refuses a dropped check, an ungoverned check and a
check naming a contract the registry does not hold.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract, Reading, from_document
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "skeleton_gate"
POLICY = ROOT / "policies" / "runs" / "skeleton_gate"
ENTRYPOINT = "data.runs.skeleton_gate.deny"
GATE = "contracts/skeleton-gate.toml"
SKELETON = "contracts/skeleton-acceptance.toml"
ORDER = "contracts/load-bearing-order.toml"


class Governed(Contract):
    """One skeleton check and the registry contract that governs it."""

    component: str
    governs: str


class SkeletonChecks(Contract):
    """skeleton-checks/v1: contracts/skeleton-gate.toml."""

    CONTRACT_ID: ClassVar[str] = "skeleton-checks/v1"
    contract: Literal["skeleton-checks/v1"] = "skeleton-checks/v1"
    checks: tuple[Governed, ...]


class SkeletonGate(Contract):
    """skeleton-gate/v1: the governed checks, the declared checks and the registered ids."""

    CONTRACT_ID: ClassVar[str] = "skeleton-gate/v1"
    contract: Literal["skeleton-gate/v1"] = "skeleton-gate/v1"
    checks: tuple[Governed, ...]
    components: tuple[str, ...]
    registered: tuple[str, ...]


class _Check(Reading):
    """One acceptance check, read for its component only."""

    component: str


class _Skeleton(Reading):
    """contracts/skeleton-acceptance.toml, read for its checks."""

    checks: tuple[_Check, ...] = ()


class _Registered(Reading):
    """One registry contract, read for its id only."""

    id: str


class _Order(Reading):
    """contracts/load-bearing-order.toml, read for its registry."""

    contracts: tuple[_Registered, ...] = ()


def observe(root: Path = ROOT) -> SkeletonGate:
    """The committed gate, skeleton and registry, each validated at the boundary."""
    gate = (root / GATE).read_text(encoding="utf-8")
    governed = from_document(SkeletonChecks, tomllib.loads(gate))
    acceptance = (root / SKELETON).read_text(encoding="utf-8")
    skeleton = from_document(_Skeleton, tomllib.loads(acceptance))
    order = (root / ORDER).read_text(encoding="utf-8")
    registry = from_document(_Order, tomllib.loads(order))
    return SkeletonGate(
        checks=governed.checks,
        components=tuple(check.component for check in skeleton.checks),
        registered=tuple(entry.id for entry in registry.contracts),
    )


def judge(observed: SkeletonGate) -> tuple[Decision, str]:
    """runs.skeleton_gate's decision over the observed skeleton."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)
