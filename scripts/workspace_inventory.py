# scripts/workspace_inventory.py
"""workspace:inventory reads every aspect of the shared Databricks workspace, read-only (F.177).

Teammates deploy into one shared workspace, so before the group deploys it lists what is there:
the workspace tree, Git folders, compute, jobs and pipelines, SQL objects, MLflow, Unity Catalog
down to tables and volumes, identities, and every home's bundle deployments under .bundle. Each
call is a typed CLI list or get command, which pages for the caller where raw api get does not,
and a default-deny policy refuses any other verb before a single call. A home is walked only
through paths a listing returned, so a missing .bundle folder is never asked for. An answer that
is not a listing is refused by naming its command: an unreadable kind never reads as empty.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue, RootModel, ValidationError

from command_outcome import announce
from contract_base import Contract
from databricks_cli import cli
from library_errors import ToolFailedError
from spine import decide, enforce, evaluate, halted, reasons, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "workspace:inventory"
SUBJECT = "workspace_inventory"
POLICY = ROOT / "policies" / "runs" / "workspace_inventory"
ENTRYPOINT = "data.runs.workspace_inventory.deny"
USAGE = "usage: mise run run workspace:inventory [--ids]"
# F.181: the deploy's inputs read by id -- the SQL warehouse, the principal jobs run as and the
# Slack destination -- keeping only the fields that name them, so nothing else is printed.
IDS_FLAG = "--ids"
ID_KINDS = ("warehouses", "service_principals", "notification_destinations")
ID_FIELDS = ("id", "name", "applicationId", "displayName", "display_name", "destination_type")
# THE API'S OWN HOME PATHS: workspace list names objects as /Users/<email>/...
HOMES = "/Users"
SHARED = "/Shared"
BUNDLES = ".bundle"
WALK = ("workspace", "list")

Runner = Callable[[tuple[str, ...]], str]


class Kind(Contract):
    """One aspect of the workspace, the CLI command that lists it, and what it is listed under."""

    name: str
    argv: tuple[str, ...]
    scope: Literal["workspace", "catalog", "schema"] = "workspace"


KINDS: tuple[Kind, ...] = (
    Kind(name="workspace", argv=("workspace", "list", "/")),
    Kind(name="git_folders", argv=("repos", "list")),
    Kind(name="jobs", argv=("jobs", "list")),
    Kind(name="clusters", argv=("clusters", "list")),
    Kind(name="instance_pools", argv=("instance-pools", "list")),
    Kind(name="cluster_policies", argv=("cluster-policies", "list")),
    Kind(name="pipelines", argv=("pipelines", "list-pipelines")),
    Kind(name="warehouses", argv=("warehouses", "list")),
    Kind(name="dashboards", argv=("lakeview", "list")),
    Kind(name="queries", argv=("queries", "list")),
    Kind(name="alerts", argv=("alerts", "list")),
    Kind(name="experiments", argv=("experiments", "list-experiments")),
    Kind(name="registered_models", argv=("registered-models", "list")),
    Kind(name="serving_endpoints", argv=("serving-endpoints", "list")),
    Kind(name="catalogs", argv=("catalogs", "list")),
    Kind(name="schemas", argv=("schemas", "list"), scope="catalog"),
    Kind(name="tables", argv=("tables", "list"), scope="schema"),
    Kind(name="volumes", argv=("volumes", "list"), scope="schema"),
    Kind(name="external_locations", argv=("external-locations", "list")),
    Kind(name="storage_credentials", argv=("storage-credentials", "list")),
    Kind(name="connections", argv=("connections", "list")),
    Kind(name="secret_scopes", argv=("secrets", "list-scopes")),
    Kind(name="users", argv=("users", "list")),
    Kind(name="groups", argv=("groups", "list")),
    Kind(name="service_principals", argv=("service-principals", "list")),
    # F.181: prod's Slack alerts reach a destination looked up by name; list it read-only.
    Kind(name="notification_destinations", argv=("notification-destinations", "list")),
)


class Command(Contract):
    """One command the inventory would run, named by its verb for the policy."""

    name: str
    verb: str
    line: str


class InventoryRequest(Contract):
    """workspace-inventory-request/v1: every command the inventory would run, judged first."""

    CONTRACT_ID: ClassVar[str] = "workspace-inventory-request/v1"

    contract: Literal["workspace-inventory-request/v1"] = "workspace-inventory-request/v1"
    commands: tuple[Command, ...]


class _Listing(RootModel[tuple[dict[str, JsonValue], ...]]):
    """A CLI list command's JSON answer: one object per item."""


def _cli(argv: tuple[str, ...]) -> str:
    """The workspace's own answer, read through databricks_cli as JSON."""
    return cli(_Listing, *argv, "-o", "json").model_dump_json()


def proposal() -> InventoryRequest:
    """Every declared kind's command and the bundle walk, before anything is called."""
    declared = [*((kind.name, kind.argv) for kind in KINDS), ("bundles", WALK)]
    commands = (Command(name=name, verb=argv[1], line=" ".join(argv)) for name, argv in declared)
    return InventoryRequest(commands=tuple(commands))


def _listing(run: Runner, argv: tuple[str, ...]) -> tuple[dict[str, JsonValue], ...]:
    """One command's items; an answer that is not a listing is refused by naming the command."""
    try:
        return _Listing.model_validate_json(run(argv)).root
    except ValidationError as unreadable:
        raise ToolFailedError(
            f"databricks {' '.join(argv)} answered something that is not a listing",
            remediation="Read that command's own output, then run workspace:inventory again.",
            tool="databricks",
        ) from unreadable


def _text(item: dict[str, JsonValue], key: str) -> str:
    value = item.get(key)
    return value if isinstance(value, str) else ""


def _directories(run: Runner, path: str) -> list[str]:
    """The directories a workspace listing returns under path."""
    listed = _listing(run, (*WALK, path))
    return [_text(one, "path") for one in listed if _text(one, "object_type") == "DIRECTORY"]


def _bundles(run: Runner) -> list[JsonValue]:
    """Every deployment under each home's and /Shared's .bundle folder, through listed paths.

    A production target deploys to a shared root_path, so /Shared/.bundle holds the deployments
    whose state a prod deploy of the same bundle would take over (F.177).
    """
    found: list[JsonValue] = []
    for root in [*_directories(run, HOMES), SHARED]:
        folder = f"{root}/{BUNDLES}"
        if folder in _directories(run, root):
            found.extend(_directories(run, folder))
    return found


def _kinds(run: Runner) -> dict[str, JsonValue]:
    """How many of each kind the workspace lists, catalogs and schemas opening their children."""
    counts: dict[str, JsonValue] = {}
    top: list[tuple[str, ...]] = [()]
    catalogs: list[tuple[str, ...]] = []
    schemas: list[tuple[str, ...]] = []
    for kind in KINDS:
        under = {"workspace": top, "catalog": catalogs, "schema": schemas}[kind.scope]
        items = [one for parent in under for one in _listing(run, (*kind.argv, *parent))]
        counts[kind.name] = len(items)
        if kind.name == "catalogs":
            catalogs = [(_text(one, "name"),) for one in items if _text(one, "name")]
        if kind.name == "schemas":
            schemas = [(_text(one, "catalog_name"), _text(one, "name")) for one in items]
    return counts


def _ids(run: Runner) -> dict[str, JsonValue]:
    """Each deploy-input kind's items, cut to the naming fields (F.181)."""
    listed: dict[str, JsonValue] = {}
    for kind in KINDS:
        if kind.name in ID_KINDS:
            rows: list[JsonValue] = [
                {key: item[key] for key in ID_FIELDS if key in item}
                for item in _listing(run, kind.argv)
            ]
            listed[kind.name] = rows
    return listed


def main(argv: Sequence[str] | None = None, *, run: Runner | None = None) -> int:
    """workspace:inventory -- judge every command first, then list each kind and every bundle."""
    args = list(sys.argv[1:] if argv is None else argv)
    by_id = args == [IDS_FLAG]
    if args and not by_id:
        rejected = schema_verdict(SUBJECT, InventoryRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    request = proposal()
    observation = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return enforce(announce(COMMAND, decision, "verb_refused", reasons(found), observation))
    reader = run or _cli
    if by_id:
        try:
            ids = _ids(reader)
        except (OSError, ValueError, ToolFailedError) as unreadable:
            reason = f"the workspace could not be read: {unreadable}"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
            return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, observation))
        message = f"{len(ids)} deploy-input kind(s) listed by name and id, read-only"
        return enforce(announce(COMMAND, decision, "ids_listed", message, ids))
    try:
        kinds, bundles = _kinds(reader), _bundles(reader)
    except (OSError, ValueError, ToolFailedError) as unreadable:
        reason = f"the workspace could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, observation))
    listed: dict[str, JsonValue] = {"kinds": kinds, "bundles": bundles}
    message = f"{len(kinds)} kinds and {len(bundles)} bundle deployment(s) listed, read-only"
    return enforce(announce(COMMAND, decision, "inventory_listed", message, listed))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
