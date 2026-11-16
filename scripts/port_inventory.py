# scripts/port_inventory.py
"""port-inventory/v1: what a sibling imported from this repository and what it owes it (D.274).

Ported from cs1090a-data-science, its PI.93. Every sibling and every project generated from the
template keeps one: each capability with its evidence here, its state there, and for one built
there, its upstream disposition. IDS ARE UNIQUE, BY MODEL: cs1090a shipped one id twice when a
spec ran twice and nothing refused it, because the file had no model. A registry that relies on
care fails exactly when an operation is repeated; a validated one refuses it where it is read.

GENERAL HERE, BY DESIGN. A sibling numbers its own entries (cs1090a's are PI.n), so an id is any
capitalised prefix and a number. The field naming this repository's evidence keeps its name,
cscie103, because every sibling ports from here.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from contract_base import Contract, from_document

# WHAT A CAPABILITY BUILT IN A SIBLING OWES THIS REPOSITORY: pending until it is merged here,
# then the merge commit; or declined, with the reason.
UPSTREAM = r"^(pending|ported:[0-9a-f]{40}|declined:.+)$"
STATES = Literal["present", "partial", "missing", "not-applicable", "new", "check"]


class Capability(Contract):
    """One capability, its evidence in this repository, and its state in the sibling."""

    id: str = Field(pattern=r"^[A-Z][A-Z0-9]*[.][0-9]+$")
    name: str = Field(min_length=1)
    cscie103: tuple[str, ...]
    tasks: tuple[str, ...] = ()
    # SCRIPTS, BY PATH, FOR THE HUB'S SURVEY (D.322): a capability may be a script, not a task.
    scripts: tuple[str, ...] = ()
    state: STATES
    note: str | None = None
    upstream: str | None = Field(default=None, pattern=UPSTREAM)

    @model_validator(mode="after")
    def _upstream_only_for_new(self) -> Self:
        """Built in the sibling owes a disposition here; imported from here owes nothing back."""
        if (self.state == "new") != (self.upstream is not None):
            raise ValueError(f"{self.id}: upstream is required exactly when state is new")
        return self


def _each_once(entries: tuple[Capability, ...]) -> None:
    """One entry per id: an id is issued once and never reused."""
    ids = [entry.id for entry in entries]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        raise ValueError(f"declared more than once: {duplicated}")


class PortInventory(Contract):
    """A sibling's whole inventory: what it read here, and every capability it found."""

    contract: Literal["port-inventory/v1"]
    source: str = Field(min_length=1)
    read_through: str = Field(pattern=r"^[0-9a-f]{40}$")
    commits_read: int = Field(ge=1)
    capability: tuple[Capability, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _each_id_once(self) -> Self:
        """One entry per id: an id is issued once and never reused."""
        _each_once(self.capability)
        return self


def read_inventory(path: Path) -> PortInventory:
    """The inventory at path, parsed straight into its contract."""
    return from_document(PortInventory, tomllib.loads(path.read_text(encoding="utf-8")))


# A HUB LEDGER'S DISPOSITION NAMES A PLAN ID (D.333): the hub step that ported the capability, or
# the plan decision that declined it, so the plan decides; never a commit, which the pii gate
# refused, and which no plan reading can resolve.
DISPOSITION = r"^(pending|ported:[A-Z][A-Z0-9]*[.][0-9]+|declined:[A-Z][A-Z0-9]*[.][0-9]+)$"


class LedgerEntry(Capability):
    """A capability in the hub's ledger of a sibling, its disposition a plan id (D.333)."""

    upstream: str | None = Field(default=None, pattern=DISPOSITION)


class SiblingLedger(Contract):
    """sibling-ledger/v2: the hub's account of one sibling's capabilities (D.322, D.333).

    NO COMMIT ID: every survey run records the sibling's head, so a copy here would go stale, and a
    raw commit id in committed data is refused at source by the pii gate.
    """

    contract: Literal["sibling-ledger/v2"]
    source: str = Field(min_length=1)
    capability: tuple[LedgerEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _each_id_once(self) -> Self:
        """One entry per id, as in a sibling's own inventory."""
        _each_once(self.capability)
        return self


def read_ledger(path: Path) -> SiblingLedger:
    """A sibling's ledger in the hub, parsed straight into its contract (D.322)."""
    return from_document(SiblingLedger, tomllib.loads(path.read_text(encoding="utf-8")))
