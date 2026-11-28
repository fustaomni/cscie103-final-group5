# tests/test_skeleton_acceptance.py
"""The walking skeleton's acceptance checks are declared before it is built (A.17).

The timeline's acceptance contract names nine components, each with the minimum real behavior
it must show, the owner who shows it and the evidence that passes it. Declaring them first means
the skeleton is judged against what was agreed, not against what it happened to produce.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "contracts" / "skeleton-acceptance.toml"
COMPONENTS = (
    "Data",
    "Bronze",
    "Silver",
    "Gold",
    "MLflow",
    "Predictions",
    "Dashboard",
    "Deployment",
    "Integration",
)


class _Check(Reading):
    component: str
    behavior: str
    owner: str
    evidence: str


class _Contract(Reading):
    checks: tuple[_Check, ...] = ()


def test_every_component_declares_its_owner_and_passing_evidence() -> None:
    """The nine components in the contract's order, each with behavior, owner and evidence."""
    assert CONTRACT.is_file(), CONTRACT
    document = tomllib.loads(CONTRACT.read_text(encoding="utf-8"))
    checks = nonempty(from_document(_Contract, document).checks)
    assert tuple(one.component for one in checks) == COMPONENTS
    blank = [one.component for one in checks if not (one.behavior and one.owner and one.evidence)]
    assert blank == [], blank
