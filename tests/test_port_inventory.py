# tests/test_port_inventory.py
"""D.274: the port inventory is a contract, port-inventory/v1, ported from cs1090a (its PI.93).

Every sibling and every project generated from the template keeps an inventory of what it
imported from this repository and what it built that this repository lacks. Read through a
strict contract, a repeated id, an unknown upstream disposition, or a disposition on an entry
that was not built in the sibling is refused where the file is read, not later.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from port_inventory import PortInventory, read_inventory

READ_THROUGH = "0123456789abcdef0123456789abcdef01234567"
ENTRY = """
[[capability]]
id = "PI.93"
name = "the port inventory as a contract"
cscie103 = ["D.274"]
state = "new"
upstream = "pending"
"""


def _inventory(tmp_path: Path, *entries: str) -> Path:
    head = (
        'contract = "port-inventory/v1"\n'
        'source = "cscie103-data-engineering"\n'
        f'read_through = "{READ_THROUGH}"\n'
        "commits_read = 1\n"
    )
    path = tmp_path / "port-inventory.toml"
    path.write_text(head + "".join(entries), encoding="utf-8")
    return path


def test_a_ledger_disposition_names_a_step_never_a_commit() -> None:
    """sibling-ledger/v2 ports to a plan step and declines by a decision; a commit is refused."""
    from pydantic import ValidationError

    from contract_base import from_document
    from port_inventory import LedgerEntry

    base = {"id": "DS.1", "name": "capability DS.1", "cscie103": [], "state": "new"}
    for kept in ("pending", "ported:D.279", "declined:X.4"):
        assert from_document(LedgerEntry, {**base, "upstream": kept}).upstream == kept
    for refused in ("ported:" + "a" * 40, "declined:a free reason"):
        try:
            from_document(LedgerEntry, {**base, "upstream": refused})
        except ValidationError:
            continue
        raise AssertionError(f"{refused!r} was accepted")


def test_the_inventory_is_read_through_its_contract(tmp_path: Path) -> None:
    inventory = read_inventory(_inventory(tmp_path, ENTRY))
    assert isinstance(inventory, PortInventory)
    assert [entry.id for entry in inventory.capability] == ["PI.93"]
    assert inventory.capability[0].cscie103 == ("D.274",)


def test_a_repeated_id_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="declared more than once"):
        read_inventory(_inventory(tmp_path, ENTRY, ENTRY))


def test_an_upstream_disposition_is_pending_ported_or_declined(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        read_inventory(_inventory(tmp_path, ENTRY.replace('"pending"', '"someday"')))


def test_upstream_is_required_exactly_when_state_is_new(tmp_path: Path) -> None:
    imported = ENTRY.replace('state = "new"', 'state = "present"')
    with pytest.raises(ValidationError, match="exactly when state is new"):
        read_inventory(_inventory(tmp_path, imported))


def test_a_siblings_own_id_prefix_is_accepted(tmp_path: Path) -> None:
    inventory = read_inventory(_inventory(tmp_path, ENTRY.replace('"PI.93"', '"HW.7"')))
    assert inventory.capability[0].id == "HW.7"
