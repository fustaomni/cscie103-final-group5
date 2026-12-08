# scripts/authorization_matrix.py
"""Access is granted only by declaration (D.14, SEC-001).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is every grant
resources/unity_catalog.yml declares, beside contracts/security-matrix.toml. authorization-matrix/v1
validates both; runs.authorization_matrix refuses a grant no role declares and a grant outside
its role's row.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "authorization_matrix"
POLICY = ROOT / "policies" / "runs" / "authorization_matrix"
ENTRYPOINT = "data.runs.authorization_matrix.deny"
MATRIX = "contracts/security-matrix.toml"
GRANTS = "resources/unity_catalog.yml"
COMMAND = "security-matrix:gate"


class Permit(Contract):
    """One governed object and the actions a role may take on it."""

    object: str
    actions: tuple[str, ...]


class Role(Contract):
    """One role: the principal it is granted through, and its row."""

    role: str
    principal: str
    permits: tuple[Permit, ...]


class SecurityMatrix(Contract):
    """security-matrix/v1: contracts/security-matrix.toml."""

    CONTRACT_ID: ClassVar[str] = "security-matrix/v1"
    contract: Literal["security-matrix/v1"] = "security-matrix/v1"
    roles: tuple[Role, ...]


class Grant(Contract):
    """One privilege on one object to one principal, as the bundle declares it."""

    object: str
    principal: str
    action: str


class Authorization(Contract):
    """authorization-matrix/v1: the declared roles beside every declared grant."""

    CONTRACT_ID: ClassVar[str] = "authorization-matrix/v1"
    contract: Literal["authorization-matrix/v1"] = "authorization-matrix/v1"
    roles: tuple[Role, ...]
    grants: tuple[Grant, ...]


class _Granted(Reading):
    """One grants entry of a bundle resource."""

    principal: str
    privileges: tuple[str, ...] = ()


class _Resource(Reading):
    """A bundle resource, read for its name and grants only."""

    name: str
    grants: tuple[_Granted, ...] = ()


class _Resources(Reading):
    """The bundle's governed resources."""

    schemas: dict[str, _Resource] = Field(default_factory=dict)
    volumes: dict[str, _Resource] = Field(default_factory=dict)


class _Bundle(Reading):
    """resources/unity_catalog.yml, read for its resources."""

    resources: _Resources


def granted(bundle: _Bundle) -> tuple[Grant, ...]:
    """Every privilege the bundle grants, one Grant per object, principal and action."""
    kinds = (("schema", bundle.resources.schemas), ("volume", bundle.resources.volumes))
    return tuple(
        Grant(object=f"{kind}:{resource.name}", principal=entry.principal, action=action)
        for kind, declared in kinds
        for resource in declared.values()
        for entry in resource.grants
        for action in entry.privileges
    )


def observe(root: Path = ROOT) -> Authorization:
    """The committed matrix and grants, validated at the boundary."""
    text = (root / MATRIX).read_text(encoding="utf-8")
    matrix = from_document(SecurityMatrix, tomllib.loads(text))
    grants = (root / GRANTS).read_text(encoding="utf-8")
    bundle = from_document(_Bundle, yaml.safe_load(grants))
    return Authorization(roles=matrix.roles, grants=granted(bundle))


def judge(observed: Authorization) -> tuple[Decision, str]:
    """runs.authorization_matrix's decision over the observed grants."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Authorization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "matrix_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The security matrix gate (D.63): judged by runs.authorization_matrix, in one pass."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        return _unjudged(f"{MATRIX} or {GRANTS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "authorization_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.grants)} grant(s), each inside its role's declared row"
    return enforce(announce(COMMAND, decision, "grants_declared", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
