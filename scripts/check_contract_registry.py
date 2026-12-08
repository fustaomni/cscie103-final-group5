# scripts/check_contract_registry.py
"""check:contract-registry -- a contract is a governed asset (D.611).

contracts/registry.toml declares the families and, for each contract, its family, path, author
role, approver role, state and approved sha256. A contract outside a declared family, an approval
by the contract's own author role, and an approval whose sha256 no longer matches the contract's
bytes are each refused: an edited contract is a draft again until it is approved anew.

JUDGE EVERYTHING, THEN REPORT: every entry and every contract file is read before any verdict. A
missing or malformed registry halts: an absent registry would read as nothing to govern.

ON THE SPINE: contract-registry/v1 is the evidence and contracts.registry decides.
"""

from __future__ import annotations

import hashlib
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check:contract-registry"
SUBJECT = "registry"
POLICY = ROOT / "policies" / "contracts" / "registry"
ENTRYPOINT = "data.contracts.registry.deny"
USAGE = "usage: mise run run check:contract-registry"
REGISTRY = Path("contracts") / "registry.toml"

State = Literal["draft", "approved"]


class Family(Contract):
    """One declared family: an id and the folder its contracts live in."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    path: str = Field(min_length=1)


class Entry(Contract):
    """One registered contract as the registry declares it."""

    id: str = Field(min_length=1)
    family: str = Field(min_length=1)
    path: str = Field(min_length=1)
    author: str = Field(min_length=1)
    approver: str | None = None
    state: State
    approved_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Registry(Contract):
    """contracts/registry.toml: the declared families and every governed contract."""

    families: tuple[Family, ...] = Field(min_length=1)
    contracts: tuple[Entry, ...] = ()


class Governed(Contract):
    """One contract as observed: its declaration and the digest of its bytes now."""

    id: str
    family: str
    author: str
    approver: str | None
    state: State
    approved_sha256: str | None
    actual_sha256: str


class RegistryObservation(Contract):
    """contract-registry/v1: the declared families and every contract with its current digest."""

    contract: Literal["contract-registry/v1"] = "contract-registry/v1"
    families: tuple[str, ...]
    contracts: tuple[Governed, ...]


def observe(root: Path) -> RegistryObservation:
    """The registry and every contract's bytes, read before any verdict."""
    text = (root / REGISTRY).read_text(encoding="utf-8")
    # JSON MODE, AS EVERY CONTRACT FILE IS READ: strict refuses a list for a tuple from Python.
    registry = from_document(Registry, tomllib.loads(text))
    governed: list[Governed] = []
    for entry in registry.contracts:
        digest = hashlib.sha256((root / entry.path).read_bytes()).hexdigest()
        governed.append(
            Governed(
                id=entry.id,
                family=entry.family,
                author=entry.author,
                approver=entry.approver,
                state=entry.state,
                approved_sha256=entry.approved_sha256,
                actual_sha256=digest,
            )
        )
    return RegistryObservation(
        families=tuple(sorted(family.id for family in registry.families)),
        contracts=tuple(governed),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """check:contract-registry: observed, judged by contracts.registry, reported in one pass."""
    if list(sys.argv[1:] if argv is None else argv):
        rejected = schema_verdict(SUBJECT, RegistryObservation, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        observed = observe(root)
    except (OSError, ValueError) as unreadable:
        reason = f"the evidence could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    data = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "registry_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    governed = len(observed.contracts)
    families = len(observed.families)
    message = f"{governed} contract(s) in {families} declared family(ies), every approval holding"
    return enforce(announce(COMMAND, decision, "contracts_governed", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
