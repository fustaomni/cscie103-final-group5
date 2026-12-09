# scripts/workspace_members.py
"""workspace:members [--yes] reconciles a project's Databricks workspace members (D.511).

Teammates reach the project's schema through one team group, never through grants to a person:
Unity Catalog asks for groups and least privilege, and a teammate leaving then changes one
membership. The declared list, contracts/workspace-members.toml, names each teammate by the email
they sign in with and changes only by review. This compares it with the workspace's users, the
team group's members and the group's privileges: a declared email with no user is added, one
outside the group joins it, and a missing privilege is granted; an undeclared member or a
privilege beyond the team's is reported, never removed here. Users are created through the
workspace SCIM route and joined to the account group through the account route, which an
identity-federated workspace accepts. A DRY RUN UNLESS --yes.
"""

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal
from urllib.parse import quote

from pydantic import ConfigDict, Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from databricks_cli import CatalogPermissions, call, cli
from library_errors import ToolFailedError
from project_identity import load
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "workspace:members"
SUBJECT = "workspace_members"
POLICY = ROOT / "policies" / "runs" / "workspace_members"
ENTRYPOINT = "data.runs.workspace_members.deny"
USAGE = "usage: mise run run workspace:members [--yes]"
DECLARED = ROOT / "contracts" / "workspace-members.toml"
USERS = "/api/2.0/preview/scim/v2/Users"
GROUPS = "/api/2.0/account/scim/v2/Groups"
USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
GROUP_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"
PATCH_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
PERMISSIONS = "/api/2.1/unity-catalog/permissions"
# THE TEAM READS AND WRITES ITS SCHEMA (D.511); the CI principal deploys the schema itself.
SCHEMA_PRIVILEGES = ("USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE")
CATALOG_PRIVILEGES = ("USE_CATALOG",)
# A FULL PAGE MAY BE A TRUNCATED ONE: refused, never reasoned on.
PAGE = 1000


class Inventory(Contract):
    """The declared members beside what the workspace and the team group report."""

    declared: tuple[str, ...]
    team_group: str
    users: tuple[str, ...]
    members: tuple[str, ...]
    schema_privileges: tuple[str, ...]
    catalog_privileges: tuple[str, ...]


class MembersRequest(Contract):
    """workspace-members-request/v1: what a reconciliation proposes, judged by policy."""

    CONTRACT_ID: ClassVar[str] = "workspace-members-request/v1"

    contract: Literal["workspace-members-request/v1"] = "workspace-members-request/v1"
    team_group: str
    additions: tuple[str, ...]
    memberships: tuple[str, ...]
    removals: tuple[str, ...]
    grants_missing: tuple[str, ...]
    grants_extra: tuple[str, ...]
    execute: bool


class _Vendor(Reading):
    model_config = ConfigDict(populate_by_name=True)


class _User(_Vendor):
    id: str
    user_name: str = Field(alias="userName")


class _Users(_Vendor):
    resources: tuple[_User, ...] = Field(default=(), alias="Resources")


class _Member(_Vendor):
    value: str


class _Group(_Vendor):
    id: str
    members: tuple[_Member, ...] = ()


class _Groups(_Vendor):
    resources: tuple[_Group, ...] = Field(default=(), alias="Resources")


class _Teammate(Reading):
    email: str


class _Declaration(Reading):
    contract: Literal["workspace-members/v1"]
    members: tuple[_Teammate, ...] = ()


def _users() -> dict[str, str]:
    """Every workspace user's id and the email it signs in with; a full page is refused."""
    listed = cli(_Users, "api", "get", f"{USERS}?count={PAGE}").resources
    if len(listed) >= PAGE:
        raise ToolFailedError(
            f"the workspace returned a full page of {PAGE} users, so the list may be truncated",
            remediation="Page through the workspace's users before reconciling.",
            tool="databricks",
        )
    return {user.id: user.user_name for user in listed}


def _group(name: str) -> _Group | None:
    query = quote(f'displayName eq "{name}"')
    found = cli(_Groups, "api", "get", f"{GROUPS}?filter={query}").resources
    return found[0] if found else None


def _held(securable: str, full_name: str, principal: str) -> tuple[str, ...]:
    current = cli(CatalogPermissions, "api", "get", f"{PERMISSIONS}/{securable}/{full_name}")
    assignments = current.privilege_assignments
    return tuple(p for one in assignments if one.principal == principal for p in one.privileges)


def observed() -> Inventory:
    """The declared list beside the workspace's users and the team group, read from the API."""
    identity = load(ROOT)
    text = DECLARED.read_text(encoding="utf-8")
    declared = from_document(_Declaration, tomllib.loads(text)).members
    # NAMED FROM THE PROJECT'S IDENTITY, so each project's team is its own group.
    name = f"{identity.name}-team"
    users = _users()
    group = _group(name)
    found = () if group is None else group.members
    members = tuple(users[member.value] for member in found if member.value in users)
    schema = f"{identity.catalog}.{identity.default_schema}"
    return Inventory(
        declared=tuple(one.email for one in declared),
        team_group=name,
        users=tuple(users.values()),
        members=members,
        schema_privileges=_held("schema", schema, name),
        catalog_privileges=_held("catalog", identity.catalog, name),
    )


def proposal(inventory: Inventory, *, execute: bool) -> MembersRequest:
    """What the declared list asks of the workspace: additions, memberships and grants."""
    users, members = set(inventory.users), set(inventory.members)
    wanted = set(SCHEMA_PRIVILEGES) | set(CATALOG_PRIVILEGES)
    held = set(inventory.schema_privileges) | set(inventory.catalog_privileges)
    return MembersRequest(
        team_group=inventory.team_group,
        additions=tuple(email for email in inventory.declared if email not in users),
        memberships=tuple(email for email in inventory.declared if email not in members),
        removals=tuple(sorted(members - set(inventory.declared))),
        grants_missing=tuple(sorted(wanted - held)),
        grants_extra=tuple(sorted(set(inventory.schema_privileges) - set(SCHEMA_PRIVILEGES))),
        execute=execute,
    )


def send(request: MembersRequest) -> bool:
    """Add each user, join each to the team group, and grant what it lacks."""
    identity = load(ROOT)
    for email in request.additions:
        body = {"schemas": [USER_SCHEMA], "userName": email}
        call("api", "post", USERS, "--json", json.dumps(body))
    group = _group(request.team_group)
    if group is None:
        body = {"schemas": [GROUP_SCHEMA], "displayName": request.team_group}
        call("api", "post", GROUPS, "--json", json.dumps(body))
        group = _group(request.team_group)
    if group is None:
        return False
    ids = {email: user_id for user_id, email in _users().items()}
    joining = [{"value": ids[email]} for email in request.memberships if email in ids]
    if len(joining) != len(request.memberships):
        return False
    if joining:
        operation = {"op": "add", "path": "members", "value": joining}
        patch = {"schemas": [PATCH_SCHEMA], "Operations": [operation]}
        call("api", "patch", f"{GROUPS}/{group.id}", "--json", json.dumps(patch))
    schema = f"{identity.catalog}.{identity.default_schema}"
    for securable, full_name, privileges in (
        ("schema", schema, SCHEMA_PRIVILEGES),
        ("catalog", identity.catalog, CATALOG_PRIVILEGES),
    ):
        missing = [p for p in request.grants_missing if p in privileges]
        if missing:
            change = {"principal": request.team_group, "add": missing}
            path = f"{PERMISSIONS}/{securable}/{full_name}"
            call("api", "patch", path, "--json", json.dumps({"changes": [change]}))
    return True


def _report(request: MembersRequest) -> str:
    """What is reported and left alone: an undeclared member, a privilege beyond the team's."""
    named = ""
    if request.removals:
        removals = ", ".join(request.removals)
        named += f"; not declared, remove by hand if no longer wanted: {removals}"
    if request.grants_extra:
        named += f"; held beyond the team's privileges: {', '.join(request.grants_extra)}"
    return named


def main(
    argv: Sequence[str] | None = None,
    *,
    observe: Callable[[], Inventory] | None = None,
    apply: Callable[[MembersRequest], bool] | None = None,
) -> int:
    """workspace:members [--yes] -- observe, propose, judge, then report or apply."""
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg != "--yes" for arg in args):
        rejected = schema_verdict(SUBJECT, MembersRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    execute = "--yes" in args
    try:
        inventory = (observe or observed)()
    except (OSError, ValueError, ToolFailedError) as unreadable:
        reason = f"the workspace members could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    request = proposal(inventory, execute=execute)
    observation = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "workspace_members_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observation))
    report = _report(request)
    if not (request.additions or request.memberships or request.grants_missing):
        message = f"nothing to add, join or grant{report}"
        return enforce(announce(COMMAND, decision, "applied", message, observation))
    planned = (
        f"add {', '.join(request.additions) or 'nobody'}, "
        f"join {', '.join(request.memberships) or 'nobody'} to {request.team_group}, "
        f"grant {', '.join(request.grants_missing) or 'nothing'}"
    )
    if not execute:
        message = f"would {planned}{report}; run with --yes to apply"
        return enforce(announce(COMMAND, decision, "apply_planned", message, observation))
    try:
        done = (apply or send)(request)
    except (OSError, ValueError, ToolFailedError):
        done = False
    if not done:
        reason = f"the workspace did not take every change for {request.team_group}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "apply_incomplete", reason, observation))
    return enforce(announce(COMMAND, decision, "applied", f"did {planned}{report}", observation))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
