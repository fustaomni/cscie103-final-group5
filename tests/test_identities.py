# tests/test_identities.py
"""F.12: every pipeline identity holds only the grants contracts/identities.toml declares.

What an identity really holds comes from two places: its role in the security matrix and its
group's catalog privileges from the identity bootstrap. Both are read through their own models
and held to the declaration, so a grant added on either side and not declared is refused.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from authorization_matrix import MATRIX, SecurityMatrix
from bootstrap_identity import desired
from contract_base import from_document
from identities import Identity, observe
from nonvacuous import nonempty
from project_identity import load

ROOT = Path(__file__).resolve().parent.parent
NAMED = ("provisioner", "deployer", "runtime", "readers")


def _matrix() -> SecurityMatrix:
    text = (ROOT / MATRIX).read_text(encoding="utf-8")
    return from_document(SecurityMatrix, tomllib.loads(text))


def _group(identity: Identity) -> str | None:
    """The bootstrap group the identity is, by the name desired() gives it."""
    if identity.bootstrap_group is None:
        return None
    names = load(ROOT)
    if identity.bootstrap_group == "reader_group":
        return names.reader_group
    return next(one for one in desired(names).groups if one != names.reader_group)


def _held(identity: Identity, matrix: SecurityMatrix) -> dict[str, frozenset[str]]:
    held: dict[str, set[str]] = {}
    for role in matrix.roles:
        if role.role == identity.matrix_role:
            for permit in role.permits:
                held.setdefault(permit.object, set()).update(permit.actions)
    group = _group(identity)
    if group is not None:
        for granted in desired(load(ROOT)).catalog_grants.values():
            if group in granted:
                held.setdefault("catalog", set()).update(granted[group])
    return {name: frozenset(actions) for name, actions in held.items()}


def _declared(identity: Identity) -> dict[str, frozenset[str]]:
    return {permit.object: frozenset(permit.actions) for permit in identity.grants}


def test_each_identity_holds_only_its_declared_grants() -> None:
    """Each identity holds exactly what it declares, and every matrix role has an identity."""
    declared = observe(ROOT)
    matrix = _matrix()
    assert tuple(one.identity for one in declared.identities) == NAMED, declared
    for identity in nonempty(declared.identities):
        assert _held(identity, matrix) == _declared(identity), identity.identity
    claimed = {one.matrix_role for one in declared.identities}
    assert {role.role for role in matrix.roles} <= claimed, claimed
