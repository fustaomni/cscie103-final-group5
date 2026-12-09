# scripts/security_matrix_run.py
"""Access is granted only by declaration, proven on the live workspace after every run (D.31).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is every privilege Unity
Catalog grants today on each securable resources/unity_catalog.yml declares, read through the
CLI boundary, with the matrix's bundle names resolved for the target the job ran on.
authorization-matrix/v1 validates it, and runs.authorization_matrix, the policy the merge gate
(D.63) asks, refuses a live grant no role declares and one outside its role's row.

THE ENFORCEMENT POINT IS bundle:run: its second step, reached only once the job succeeded, so
a run whose grants drifted fails before it counts as done. A grant Unity Catalog will not show
and a name the bundle does not value both refuse: nothing unread becomes a pass.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

import yaml

from authorization_matrix import (
    GRANTS,
    MATRIX,
    SUBJECT,
    Authorization,
    Grant,
    Permit,
    Role,
    SecurityMatrix,
    _Bundle,
    judge,
)
from command_outcome import announce
from contract_base import from_document
from databricks_cli import CatalogPermissions, ResolvedBundle, cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "security-matrix:run"
PERMISSIONS = "/api/2.1/unity-catalog/permissions"
VARIABLE = re.compile(r"\$\{var\.(\w+)\}")
UNOBSERVED: tuple[type[Exception], ...] = (
    OSError,
    ValueError,
    yaml.YAMLError,
    ToolFailedError,
    ToolOutputUnreadableError,
)
Values = dict[str, str]


def resolved(target: str, root: Path = ROOT) -> Values:
    """The bundle's variables, valued as the target resolves them."""
    args = ("bundle", "validate", "-t", target, "--output", "json")
    bundle = cli(ResolvedBundle, *args, cwd=root)
    return {
        name: str(variable.value)
        for name, variable in bundle.variables.items()
        if variable.value is not None
    }


def live(kind: str, full_name: str) -> CatalogPermissions:
    """Every privilege Unity Catalog grants directly on one securable."""
    return cli(CatalogPermissions, "api", "get", f"{PERMISSIONS}/{kind}/{full_name}")


def _resolve(text: str, values: Values) -> str:
    def one(found: re.Match[str]) -> str:
        if found.group(1) not in values:
            raise ValueError(f"{text}: the bundle does not value var.{found.group(1)}")
        return values[found.group(1)]

    return VARIABLE.sub(one, text)


def securables(bundle: _Bundle, values: Values) -> tuple[tuple[str, str, str], ...]:
    """Each declared securable: its kind, the matrix's name for it and its live full name."""
    catalog = _resolve("${var.catalog}", values)
    prefix = values.get("schema_prefix", "")
    schemas = tuple(_resolve(schema.name, values) for schema in bundle.resources.schemas.values())
    if len(schemas) != 1:
        raise ValueError(f"{GRANTS} declares {len(schemas)} schemas; its volumes need one")
    (schema,) = schemas
    found = [("schema", f"schema:{schema}", f"{catalog}.{prefix}{schema}")]
    for volume in bundle.resources.volumes.values():
        name = _resolve(volume.name, values)
        found.append(("volume", f"volume:{name}", f"{catalog}.{prefix}{schema}.{name}"))
    return tuple(found)


def _role(role: Role, values: Values) -> Role:
    permits = tuple(
        Permit(object=_resolve(permit.object, values), actions=permit.actions)
        for permit in role.permits
    )
    return Role(role=role.role, principal=_resolve(role.principal, values), permits=permits)


def observe_live(values: Values, root: Path = ROOT) -> Authorization:
    """The matrix, resolved, beside every grant Unity Catalog holds on the declared securables."""
    matrix = from_document(SecurityMatrix, tomllib.loads((root / MATRIX).read_text("utf-8")))
    bundle = from_document(_Bundle, yaml.safe_load((root / GRANTS).read_text("utf-8")))
    grants = tuple(
        Grant(object=name, principal=held.principal, action=privilege)
        for kind, name, full_name in securables(bundle, values)
        for held in live(kind, full_name).privilege_assignments
        for privilege in held.privileges
    )
    roles = tuple(_role(role, values) for role in matrix.roles)
    return Authorization(roles=roles, grants=grants)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Authorization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "grants_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.31): the live grants judged by runs.authorization_matrix."""
    try:
        observed = observe_live(resolved(target, root), root)
    except UNOBSERVED as failure:
        return _unjudged(f"the live grants on {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "authorization_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.grants)} live grant(s) on {target}, each inside its role's row"
    return enforce(announce(COMMAND, decision, "grants_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
