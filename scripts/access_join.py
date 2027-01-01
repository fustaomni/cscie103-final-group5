# scripts/access_join.py
"""access:join -- the signed-in user joins one declared county reader group (F.291).

WHY. The dashboard is published with individual data permissions, so each viewer's own grants
and county_reader_filter decide what it shows. bootstrap:identity creates the county groups
empty, for readers to join, and puts only the CI principal in the reader and operators groups,
so a member's account reads nothing. This task adds the caller, read from current-user me at run
time, to the Harju or the other-counties group a bundle target declares in databricks.yml, and
(F.293) to the target's reader group, which holds the catalog and schema grants a query needs.

NO IDENTITY IS WRITTEN. The caller's address is never printed or recorded; the repository names
only the groups. runs.access_join refuses an undeclared target or county, a group the target
does not hold, the operators group (which would let a person pass the run-identity check), and a
caller already in the other county group, whom the filter would then show no row.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml
from pydantic import Field, JsonValue, RootModel

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from databricks_cli import call, cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "access:join"
SUBJECT = "access_join"
POLICY = ROOT / "policies" / "runs" / "access_join"
ENTRYPOINT = "data.runs.access_join.deny"
BUNDLE = "databricks.yml"
GROUPS_ENDPOINT = "/api/2.0/account/scim/v2/Groups"
COUNTIES = {"harju": "harju_group", "other": "other_group"}
OTHER = {"harju": "other", "other": "harju"}
OPERATORS = "operators_group"
READER = "reader_principal"
UNREADABLE = (ValueError, ToolFailedError, ToolOutputUnreadableError)
USAGE = "usage: mise run run access:join <target> <harju|other>   (signed in via auth:login)"

Reader = Callable[[tuple[str, ...]], str]
Writer = Callable[[tuple[str, ...]], None]


class _Json(RootModel[JsonValue]):
    """Any databricks command's JSON answer, typed at the boundary before a model reads it."""


class _Group(Reading):
    display: str = ""


class _Me(Reading):
    """current-user me: the signed-in user's id and the groups the workspace shows them."""

    id: str = ""
    groups: tuple[_Group, ...] = ()


class _Listed(Reading):
    display_name: str = Field(default="", alias="displayName")
    id: str = ""


class _Groups(Reading):
    """The account groups SCIM lists."""

    resources: tuple[_Listed, ...] = Field(default=(), alias="Resources")


class _Variable(Reading):
    """One declared bundle variable, read for its default."""

    default: JsonValue = None


class _Target(Reading):
    """One bundle target, read for the variables it sets."""

    variables: dict[str, JsonValue] | None = None


class _Bundle(Reading):
    """databricks.yml, read for its declared variables and each target's settings of them."""

    variables: dict[str, _Variable] | None = None
    targets: dict[str, _Target] | None = None


class AccessJoinRequest(Contract):
    """What access:join observed, judged by runs.access_join before anything changes."""

    target: str
    county: str
    declared: bool
    group: str
    other: str
    operators: str
    group_found: bool
    reader: str
    reader_found: bool
    signed_in: bool
    member_of: tuple[str, ...]


def _read(argv: tuple[str, ...]) -> str:
    """One read-only databricks command, its JSON answer read through databricks_cli."""
    return cli(_Json, *argv).model_dump_json()


def _write(argv: tuple[str, ...]) -> None:
    """The one databricks command that changes the workspace: the membership patch."""
    call(*argv)


def declared_groups(root: Path, target: str) -> dict[str, str] | None:
    """The county and operators groups a bundle target declares; None when it declares none."""
    text = (root / BUNDLE).read_text(encoding="utf-8")
    bundle = from_document(_Bundle, yaml.safe_load(text))
    chosen = (bundle.targets or {}).get(target)
    if chosen is None:
        return None
    overrides = chosen.variables or {}
    declared = bundle.variables or {}
    groups: dict[str, str] = {}
    for key in (*COUNTIES.values(), OPERATORS, READER):
        fallback = declared[key].default if key in declared else None
        named = overrides.get(key, fallback)
        if not isinstance(named, str) or not named:
            return None
        groups[key] = named
    return groups


def observe(
    root: Path, target: str, county: str, read: Reader
) -> tuple[AccessJoinRequest, dict[str, str], str]:
    """The request runs.access_join judges, with the groups' and the caller's SCIM ids."""
    groups = declared_groups(root, target) if county in COUNTIES else None
    names = groups or {}
    group = names.get(COUNTIES.get(county, ""), "")
    other = names.get(COUNTIES.get(OTHER.get(county, ""), ""), "")
    reader = names.get(READER, "")
    me: _Me | None
    try:
        me = _Me.model_validate_json(read(("current-user", "me", "-o", "json")))
        listed = _Groups.model_validate_json(read(("api", "get", GROUPS_ENDPOINT)))
    except UNREADABLE:
        me, listed = None, _Groups()
    found = {entry.display_name: entry.id for entry in listed.resources}
    request = AccessJoinRequest(
        target=target,
        county=county,
        declared=groups is not None,
        group=group,
        other=other,
        operators=names.get(OPERATORS, ""),
        group_found=bool(group) and group in found,
        reader=reader,
        reader_found=bool(reader) and reader in found,
        signed_in=me is not None and bool(me.id),
        member_of=tuple(sorted({g.display for g in me.groups} - {""})) if me else (),
    )
    ids = {name: found[name] for name in (reader, group) if name in found}
    return request, ids, me.id if me else ""


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    read: Reader = _read,
    write: Writer = _write,
) -> int:
    """access:join <target> <harju|other> -- add the signed-in user to that declared group."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request, ids, member_id = observe(root, args[0], args[1], read)
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data: dict[str, JsonValue] = {
        "target": request.target,
        "group": request.group,
        "reader": request.reader,
    }
    if decision.action != "proceed":
        code = refusal_code(decision, "join_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    # F.293: THE READER GROUP HOLDS USE CATALOG, USE SCHEMA AND SELECT; the county group's row
    # filter decides which rows. A reader needs both, or Unity Catalog refuses the schema.
    joining = [name for name in (request.reader, request.group) if name not in request.member_of]
    if not joining:
        message = f"already a member of {request.reader} and {request.group}"
        return enforce(announce(COMMAND, decision, "already_joined", message, data))
    patch = {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{"op": "add", "path": "members", "value": [{"value": member_id}]}],
    }
    for name in joining:
        try:
            write(("api", "patch", f"{GROUPS_ENDPOINT}/{ids[name]}", "--json", json.dumps(patch)))
        except UNREADABLE as failed:
            said = f"{name} was not joined: the signed-in user needs its group manager role"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, f"{said} ({type(failed).__name__})")
            return enforce(announce(COMMAND, stopped, "join_failed", said, data))
    message = f"joined {' and '.join(joining)} on {request.target}"
    return enforce(announce(COMMAND, decision, "joined", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
