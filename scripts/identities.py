# scripts/identities.py
"""F.12: the pipeline's identities and the grants each may hold, declared once.

contracts/identities.toml names the provisioner, the deployer, the runtime principal and the
readers. A grant is the security matrix's own Permit, so the two never describe one shape twice.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from authorization_matrix import Permit
from contract_base import Contract, from_document

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = "contracts/identities.toml"


class Identity(Contract):
    """One identity: what grants it, and the only grants it may hold."""

    identity: str = Field(min_length=1)
    kind: Literal["human", "service_principal", "group"]
    matrix_role: str | None = None
    bootstrap_group: Literal["reader_group", "deployers"] | None = None
    grants: tuple[Permit, ...] = ()


class Identities(Contract):
    """identities/v1: contracts/identities.toml."""

    CONTRACT_ID: ClassVar[str] = "identities/v1"
    contract: Literal["identities/v1"] = "identities/v1"
    identities: tuple[Identity, ...] = Field(min_length=1)


def observe(root: Path = ROOT) -> Identities:
    """Read the declaration, validated at the boundary."""
    text = (root / DECLARATION).read_text(encoding="utf-8")
    return from_document(Identities, tomllib.loads(text))
