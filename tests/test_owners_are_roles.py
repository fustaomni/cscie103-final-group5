# tests/test_owners_are_roles.py
"""Every owner and backup a contract names is a declared role, never a person (A.32).

contracts/roles.toml declares the six roles. The skeleton acceptance and smoke-test contracts
assign each check an owner and a backup, and each holder must be one of those role ids. The
check is structural: a person's name fails it whether or not any denylist knows the name.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
ROLES = ROOT / "contracts" / "roles.toml"
HOLDING = ("contracts/skeleton-acceptance.toml", "contracts/smoke-test.toml")
FIELDS = frozenset({"owner", "backup"})


def _walk(node: object) -> Iterator[tuple[str, object]]:
    """Every (key, value) pair in a parsed TOML document, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key), value
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _role_ids() -> set[str]:
    document = tomllib.loads(ROLES.read_text(encoding="utf-8"))
    return {str(value) for key, value in _walk(document) if key == "id"}


def _holders(path: str) -> list[tuple[str, str]]:
    document = tomllib.loads((ROOT / path).read_text(encoding="utf-8"))
    return [(key, str(value)) for key, value in _walk(document) if key in FIELDS]


def test_every_owner_and_backup_is_a_declared_role() -> None:
    """A.32: each owner and backup in the two contracts is a role id from contracts/roles.toml."""
    roles = set(nonempty(sorted(_role_ids())))
    for path in nonempty(HOLDING):
        for field, holder in nonempty(_holders(path)):
            assert holder in roles, (path, field, holder)
