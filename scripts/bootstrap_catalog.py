# scripts/bootstrap_catalog.py
"""bootstrap:catalog -- create this project's Unity Catalog catalog, idempotently (D.357).

Ported from cscie103-olap-oltp's catalog module. The catalog cannot be a bundle resource
here: a declared catalog is always created through POST /catalogs, which demands a
storage root Free Edition does not have (databricks/cli#4513), and cannot be adopted
(databricks/cli#4842). Serverless workspaces do accept CREATE CATALOG with no location,
resolving storage from Default Storage, so the catalog is created through a SQL warehouse.

THE NAME COMES FROM THE PROJECT IDENTITY, and it reaches SQL as an identifier, which cannot
be parameterised: only a plain lowercase identifier is accepted, judged by policy before any
statement. IF NOT EXISTS keeps a repeated run harmless, and a created catalog is read back,
so success means the catalog is listed rather than that a statement said so. Nothing here
ever drops anything.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Protocol

from pydantic import ValidationError

from bootstrap_identity import Names
from command_outcome import announce
from contract_base import Contract
from databricks_cli import Catalogs, StatementResponse, Warehouses, cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from project_identity import load
from spine import Decision, decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "bootstrap_catalog"
POLICY = ROOT / "policies" / "runs" / "bootstrap_catalog"
ENTRYPOINT = "data.runs.bootstrap_catalog.deny"
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*")
COMMENT = "Created by bootstrap:catalog."


class CatalogWorkspace(Protocol):
    """The three readings the catalog step needs, injected so no proof reaches a workspace."""

    def catalogs(self) -> tuple[str, ...]: ...

    def warehouses(self) -> tuple[str, ...]: ...

    def execute(self, warehouse: str, statement: str) -> str: ...


class CatalogPlan(Contract):
    """catalog-plan/v1: the catalog asked for, and what the workspace holds, before acting."""

    contract: Literal["catalog-plan/v1"] = "catalog-plan/v1"
    catalog: str
    identifier_ok: bool
    exists: bool
    warehouse: str | None
    required_suffix: str | None = None


class CatalogResult(Contract):
    outcome: Literal["present", "created", "refused", "failed"]
    message: str
    plan: CatalogPlan
    decision: Decision


def create_statement(name: str) -> str:
    """No managed location: Default Storage resolves it on a serverless workspace."""
    return f"CREATE CATALOG IF NOT EXISTS {name} COMMENT '{COMMENT}'"


def plan_catalog(
    name: str, workspace: CatalogWorkspace, required_suffix: str | None = None
) -> CatalogPlan:
    warehouses = workspace.warehouses()
    return CatalogPlan(
        catalog=name,
        identifier_ok=IDENTIFIER.fullmatch(name) is not None,
        exists=name in workspace.catalogs(),
        warehouse=warehouses[0] if warehouses else None,
        required_suffix=required_suffix,
    )


def _failed(plan: CatalogPlan, message: str) -> CatalogResult:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, message)
    return CatalogResult(outcome="failed", message=message, plan=plan, decision=stopped)


def reconcile_catalog(
    name: str, workspace: CatalogWorkspace, required_suffix: str | None = None
) -> CatalogResult:
    """Create the catalog when it is absent; leave a present one alone."""
    plan = plan_catalog(name, workspace, required_suffix)
    found = evaluate(plan, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return CatalogResult(
            outcome="refused", message=reasons(found), plan=plan, decision=decision
        )
    if plan.exists:
        message = f"catalog {name} exists; nothing to do"
        return CatalogResult(outcome="present", message=message, plan=plan, decision=decision)
    if plan.warehouse is None:
        return _failed(plan, "no SQL warehouse to create the catalog on")
    state = workspace.execute(plan.warehouse, create_statement(name))
    if state != "SUCCEEDED":
        return _failed(plan, f"CREATE CATALOG did not succeed: {state}")
    if name not in workspace.catalogs():
        return _failed(plan, f"catalog {name} is not listed after it was created")
    message = f"catalog {name} created and listed"
    return CatalogResult(outcome="created", message=message, plan=plan, decision=decision)


class DatabricksWorkspace:
    """The workspace as the Databricks CLI reads it, every answer validated."""

    def catalogs(self) -> tuple[str, ...]:
        listing = cli(Catalogs, "catalogs", "list", "--output", "json")
        return tuple(item.name for item in listing.root if item.name)

    def warehouses(self) -> tuple[str, ...]:
        listing = cli(Warehouses, "warehouses", "list", "--output", "json")
        return tuple(item.id for item in listing.root if item.id)

    def execute(self, warehouse: str, statement: str) -> str:
        body = {"warehouse_id": warehouse, "statement": statement, "wait_timeout": "50s"}
        answer = cli(
            StatementResponse, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body)
        )
        return answer.status.state or "UNKNOWN"


def _wanted(argv: Sequence[str]) -> tuple[str, str | None]:
    """The catalog to create and the suffix it must carry: a spec's, or the identity's (F.220)."""
    if not argv:
        return load().catalog, None
    # THE SPEC bootstrap:identity READS, parsed straight into its model (no_raw_parse).
    names = Names.model_validate(tomllib.loads(Path(argv[0]).read_text(encoding="utf-8")))
    return names.catalog, names.required_suffix


def _stopped(command: str, reason: str) -> int:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(command, stopped, "catalog_failed", reason, {}))


def main(argv: Sequence[str] | None = None) -> int:
    """bootstrap:catalog [spec]: the catalog a spec names, or the identity's, created if absent."""
    args = list(sys.argv[1:] if argv is None else argv)
    command = "bootstrap:catalog"
    if len(args) > 1:
        return _stopped(command, "usage: mise run run bootstrap:catalog [spec]")
    try:
        name, suffix = _wanted(args)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as unreadable:
        return _stopped(command, f"the catalog could not be read: {unreadable}")
    try:
        result = reconcile_catalog(name, DatabricksWorkspace(), suffix)
    except (ToolFailedError, ToolOutputUnreadableError) as error:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(error))
        return enforce(announce(command, stopped, "catalog_failed", str(error), {}))
    code = (
        refusal_code(result.decision, "catalog_refused")
        if result.outcome == "refused"
        else f"catalog_{result.outcome}"
    )
    data = result.model_dump(mode="json")
    return enforce(announce(command, result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
