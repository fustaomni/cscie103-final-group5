"""Provision the account identities the bundle depends on. Idempotent.

Groups the bundle grants to, and the service principal CI authenticates as.
Both are identity, so they share one mechanism rather than two.

WHY THIS IS NOT TERRAFORM
The industry split is settled: Terraform owns platform infrastructure that does
not change run-to-run -- workspaces, account-level UC objects, and IDENTITY,
including groups. Bundles own the deployable workload. Group provisioning
belongs in the Terraform layer, and on a paid tier that is where it should live.

It cannot live there here. The Terraform provider reaches account-level identity
through a `databricks.account` provider aimed at the ACCOUNT host, and Free
Edition documents no access to the account console or account-level APIs. The
endpoint this script uses is a WORKSPACE-domain route
(/api/2.0/account/scim/v2/) that workspace admins and group managers may call --
reachable here, verified 2026-09-02.

That places this squarely in the third layer of the standard governance pattern:
Terraform for the platform foundation, Bundles for Databricks-native resources,
and imperative automation for the gaps where declarative configuration cannot
reach. The alternative -- forcing identity into the bundle because it is
technically possible -- is the named anti-pattern.

MIGRATION TRIGGER: if this account moves to a paid tier, delete this script and
move the group into Terraform. It exists because of a tier limitation, not
because a script is the right home for identity.

WHY A PURPOSE-NAMED GROUP RATHER THAN `account users`
`account users` exists and would work, but it means every account user. UC best
practice is least privilege through purpose-named groups. `users` and `admins`
are workspace-local and cannot hold UC privileges at all -- the API reports that
attempt as PRINCIPAL_DOES_NOT_EXIST, which reads as a missing group but is a
category error.
"""

from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract
from databricks_cli import CatalogPermissions, GroupDetail, ScimList, call, cli
from project_identity import ProjectIdentity, load
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bootstrap:identity"
SUBJECT = "bootstrap_identity"
POLICY = ROOT / "policies" / "runs" / "bootstrap_identity"
ENTRYPOINT = "data.runs.bootstrap_identity.deny"


def _say(message: str) -> None:
    """Progress goes to stderr: stdout carries the command-outcome envelope alone (D.502)."""
    print(message, file=sys.stderr)


GROUPS_ENDPOINT = "/api/2.0/account/scim/v2/Groups"
SPS_ENDPOINT = "/api/2.0/account/scim/v2/ServicePrincipals"
# NO PROFILE HANDLING HERE, DELIBERATELY.
#
# The CLI resolves credentials in a documented order -- SDK config, then
# ENVIRONMENT VARIABLES, then the .databrickscfg DEFAULT profile -- stopping at
# the first success, and environment variables take precedence over the profile.
#
# That is exactly the branch this file used to implement in Python:
#   CI       has DATABRICKS_CLIENT_ID and _SECRET -> found at step 2
#   a laptop has neither -> falls through to the DEFAULT profile
#
# Earlier versions passed "-p cscie103" and later branched on env vars to decide
# whether to. Both were code compensating for one original choice: authenticating
# into a NAMED profile instead of DEFAULT. Removing that removes the branch, the
# heuristic, and the whole class of "which environment am I in" bug.


# The reader group is named in contracts/project-identity.toml; desired() derives it.
# WHY A SERVICE PRINCIPAL AT ALL
# CI cannot use OAuth user-to-machine: it is browser-based and interactive. The
# alternative is a personal access token in a GitHub secret -- a long-lived
# bearer credential, which is the exact exposure this repo avoided when the CLI
# offered plaintext credential storage.
#
# It also closes a gap recorded in databricks.yml: the prod target currently runs
# as a human identity. UC guidance is explicit that jobs writing to production
# should run as a service principal, because running them as a user risks
# accidental overwrites and ties job ownership to an individual.
# The principal is named in contracts/project-identity.toml; desired() derives it.

# WORKSPACE ASSIGNMENT AND GROUP MEMBERSHIP, RECONCILED HERE BECAUSE THEY WERE
# ONCE DONE BY HAND.
#
# An account-level service principal can exist and still be unable to log in: it
# must also be assigned to the workspace, with an entitlement. And it holds no UC
# privileges until it joins a group that does. Both steps were originally run as
# one-off `databricks api post/patch` commands, which meant a workspace rebuilt
# from this script would produce a principal that authenticates nowhere and can
# read nothing -- coverage claimed but not delivered.
#
# MINIMUM ENTITLEMENT, DELIBERATELY: workspace-access only. Not
# allow-cluster-create, not databricks-sql-access. CI validates and deploys
# bundles; it does not need compute. An entitlement granted just in case is one
# nobody removes later.
WORKSPACE_SPS_ENDPOINT = "/api/2.0/preview/scim/v2/ServicePrincipals"
WORKSPACE_ENTITLEMENTS = ["workspace-access"]

# Group membership rather than direct grants: UC guidance is to use groups and
# avoid granting individual principals, so a second CI identity joins the group
# instead of accumulating its own privileges.
# desired() derives the membership: the CI principal joins the reader group.

# Catalog-level grants, reconciled here because the bundle cannot own them: a
# declared catalog is always CREATED via POST /catalogs and cannot be adopted
# (databricks/cli#4842), so the catalog stays a prerequisite.
#
# GRANTED TO THE GROUP, NOT TO THE SERVICE PRINCIPAL. UC guidance is to use
# groups and avoid direct grants to individual principals; a second CI identity
# then inherits this by joining the group instead of accumulating its own grant.
#
# USE_CATALOG is required to reach anything inside. BROWSE allows listing objects
# without reading data, which is what check:prereqs and bundle validate need.
# Deliberately NOT ALL_PRIVILEGES or CREATE_SCHEMA: this identity reads and
# validates, and the schema grants it already inherits cover the rest.
CATALOG_PRIVILEGES = ("USE_CATALOG", "BROWSE")

# THE DEPLOYER GROUP CREATES THE PROJECT'S SCHEMAS (D.522) and owns what it creates. Unity
# Catalog gives CREATE_SCHEMA to a purpose-named group the CI principal joins, never to the
# principal itself, so production deploys from CI while the reader group stays read-only.
DEPLOYER_PRIVILEGES = ("USE_CATALOG", "CREATE_SCHEMA")


class Desired(Contract):
    """Every identity relation this script reconciles, derived from one declaration."""

    groups: tuple[str, ...]
    service_principals: tuple[str, ...]
    memberships: dict[str, tuple[str, ...]]
    catalog_grants: dict[str, dict[str, tuple[str, ...]]]


class Names(Contract):
    """The names a project declares before it has a client id, all bootstrap needs (D.502).

    F.220: A SPEC MAY ALSO NAME THE COUNTY AND OPERATOR GROUPS the daily job checks, and the
    suffix every name it provisions must carry, so the GitHub-deployed prod namespace is made
    from one spec and never meets a name the team's hand-built pipeline already holds.
    """

    catalog: str
    reader_group: str
    ci_principal: str
    harju_group: str | None = None
    other_group: str | None = None
    operators_group: str | None = None
    required_suffix: str | None = None

    def job_groups(self) -> tuple[str, ...]:
        """The county and operator groups this spec names, in the order the job reads them."""
        named = (self.harju_group, self.other_group, self.operators_group)
        return tuple(name for name in named if name is not None)

    def provisioned(self) -> tuple[str, ...]:
        """Every name this spec creates as its own; the CI principal keeps the name it has."""
        return (self.catalog, self.reader_group, *self.job_groups())


class NamesPlan(Contract):
    """bootstrap-identity-names/v1: the names a run provisions, judged before any call (F.220)."""

    contract: Literal["bootstrap-identity-names/v1"] = "bootstrap-identity-names/v1"
    required_suffix: str | None
    provisioned: tuple[str, ...]


def names_plan(names: ProjectIdentity | Names) -> NamesPlan:
    """The names a run would create; the identity's own carry no suffix rule."""
    if isinstance(names, Names):
        return NamesPlan(required_suffix=names.required_suffix, provisioned=names.provisioned())
    return NamesPlan(required_suffix=None, provisioned=(names.catalog, names.reader_group))


class BootstrapReport(Contract):
    """bootstrap-identity-report/v1: the CI principal's client id, declared and actual (D.502)."""

    contract: Literal["bootstrap-identity-report/v1"] = "bootstrap-identity-report/v1"
    ci_principal: str
    declared_client_id: str | None
    platform_client_id: str | None


def _operators(identity: ProjectIdentity | Names) -> dict[str, tuple[str, ...]]:
    """The operators group a spec names, joined by the CI principal (F.220).

    The daily job refuses a run whose identity is outside that group; the county groups are
    created empty, for readers to join.
    """
    if isinstance(identity, Names) and identity.operators_group is not None:
        return {identity.operators_group: (identity.ci_principal,)}
    return {}


def desired(identity: ProjectIdentity | Names) -> Desired:
    """The groups, principals, memberships and grants this project needs (D.52, D.522)."""
    deployers = f"{identity.ci_principal}-deployers"
    job_groups = identity.job_groups() if isinstance(identity, Names) else ()
    return Desired(
        groups=(identity.reader_group, deployers, *job_groups),
        service_principals=(identity.ci_principal,),
        memberships={
            identity.reader_group: (identity.ci_principal,),
            deployers: (identity.ci_principal,),
            **_operators(identity),
        },
        catalog_grants={
            identity.catalog: {
                identity.reader_group: CATALOG_PRIVILEGES,
                deployers: DEPLOYER_PRIVILEGES,
            }
        },
    )


def _existing(endpoint: str) -> dict[str, str]:
    listed = cli(ScimList, "api", "get", endpoint)
    return {r.display_name: r.id for r in listed.resources if r.display_name and r.id}


def _reconcile(endpoint: str, schema: str, names: list[str], label: str) -> None:
    present = _existing(endpoint)
    for name in names:
        if name in present:
            _say(f"ok      {label} {name} (id {present[name]})")
            continue
        call(
            "api",
            "post",
            endpoint,
            "--json",
            json.dumps({"schemas": [schema], "displayName": name}),
        )
        _say(f"created {label} {name}")


def _reconcile_workspace_assignment(principals: tuple[str, ...]) -> None:
    """Assign account service principals to the workspace so they can log in."""
    present = _existing(WORKSPACE_SPS_ENDPOINT)
    account = _existing(SPS_ENDPOINT)
    detail = cli(ScimList, "api", "get", SPS_ENDPOINT)

    app_ids = {
        r.display_name: r.application_id
        for r in detail.resources
        if r.display_name and r.application_id
    }

    for name in principals:
        if name in present:
            _say(f"ok      workspace assignment {name}")
            continue
        if name not in account:
            _say(f"SKIP    workspace assignment {name}: not an account principal")
            continue
        # POST the applicationId, NOT the SCIM id. The workspace endpoint links to
        # the account identity by application id; posting the SCIM id creates a
        # SECOND, unlinked principal -- a failure worth avoiding rather than
        # debugging later.
        call(
            "api",
            "post",
            WORKSPACE_SPS_ENDPOINT,
            "--json",
            json.dumps(
                {
                    "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServicePrincipal"],
                    "applicationId": app_ids[name],
                    "displayName": name,
                    "entitlements": [{"value": e} for e in WORKSPACE_ENTITLEMENTS],
                }
            ),
        )
        _say(f"created workspace assignment {name}")


def _reconcile_group_memberships(memberships: dict[str, tuple[str, ...]]) -> None:
    groups = _existing(GROUPS_ENDPOINT)
    principals = _existing(SPS_ENDPOINT)

    for group, members in memberships.items():
        if group not in groups:
            _say(f"SKIP    membership {group}: group does not exist")
            continue
        current = cli(GroupDetail, "api", "get", f"{GROUPS_ENDPOINT}/{groups[group]}")
        held = {m.display for m in current.members}

        for member in members:
            if member in held:
                _say(f"ok      membership {group} <- {member}")
                continue
            if member not in principals:
                _say(f"SKIP    membership {group} <- {member}: principal missing")
                continue
            call(
                "api",
                "patch",
                f"{GROUPS_ENDPOINT}/{groups[group]}",
                "--json",
                json.dumps(
                    {
                        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                        "Operations": [
                            {
                                "op": "add",
                                "path": "members",
                                "value": [{"value": principals[member]}],
                            }
                        ],
                    }
                ),
            )
            _say(f"added   membership {group} <- {member}")


def _reconcile_catalog_grants(grants: dict[str, dict[str, tuple[str, ...]]]) -> None:
    for catalog, wanted in grants.items():
        endpoint = f"/api/2.1/unity-catalog/permissions/catalog/{catalog}"
        current = cli(CatalogPermissions, "api", "get", endpoint)
        held = {a.principal: set(a.privileges) for a in current.privilege_assignments}
        for principal, privileges in wanted.items():
            missing = sorted(set(privileges) - held.get(principal, set()))
            if not missing:
                _say(f"ok      grant {catalog} -> {principal}")
                continue
            call(
                "api",
                "patch",
                endpoint,
                "--json",
                json.dumps({"changes": [{"principal": principal, "add": missing}]}),
            )
            _say(f"granted {catalog} -> {principal}: {', '.join(missing)}")


def _halt(reason: str) -> int:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, "bootstrap_halted", reason, {}))


def _declared(argv: Sequence[str]) -> tuple[ProjectIdentity | Names, str | None]:
    """The names to provision and the client id already declared: from a spec, there is none."""
    if not argv:
        identity = load()
        return identity, identity.ci_client_id
    # A PARSE STRAIGHT INTO A MODEL (no_raw_parse): the spec never exists as untyped data.
    text = Path(argv[0]).read_text(encoding="utf-8")
    return Names.model_validate(tomllib.loads(text)), None


def _client_id(principal: str) -> str | None:
    """The principal's applicationId as the platform holds it, read back after reconciling."""
    listed = cli(ScimList, "api", "get", SPS_ENDPOINT)
    found = [r.application_id for r in listed.resources if r.display_name == principal]
    return found[0] if found else None


def main(argv: Sequence[str] | None = None) -> int:
    """bootstrap:identity [spec] -- provision, read the client id back, judge it, then grant."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1:
        return _halt("usage: mise run run bootstrap:identity [spec]")
    try:
        # READ ONCE, AT THE BOUNDARY: every name below derives from the declaration (D.52).
        names, declared = _declared(args)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as unreadable:
        return _halt(f"the names could not be read: {unreadable}")
    wanted = desired(names)
    # JUDGED BEFORE ANY CALL (F.220): a name without the spec's suffix creates nothing.
    plan = names_plan(names)
    judged = evaluate(plan, SUBJECT, POLICY, ENTRYPOINT)
    verdict = decide(judged)
    if verdict.action != "proceed":
        refused = refusal_code(verdict, "bootstrap_refused")
        planned = plan.model_dump(mode="json")
        return enforce(announce(COMMAND, verdict, refused, reasons(judged), planned))
    _reconcile(
        GROUPS_ENDPOINT,
        "urn:ietf:params:scim:schemas:core:2.0:Group",
        list(wanted.groups),
        "group",
    )
    _reconcile(
        SPS_ENDPOINT,
        "urn:ietf:params:scim:schemas:core:2.0:ServicePrincipal",
        list(wanted.service_principals),
        "service principal",
    )
    report = BootstrapReport(
        ci_principal=names.ci_principal,
        declared_client_id=declared,
        platform_client_id=_client_id(names.ci_principal),
    )
    data = {**report.model_dump(mode="json"), "ci_client_id": report.platform_client_id}
    found = evaluate(report, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        refused = refusal_code(decision, "bootstrap_refused")
        return enforce(announce(COMMAND, decision, refused, reasons(found), data))
    # GRANTED ONLY AFTER THE JUDGEMENT: a principal whose client id disagrees gets no access.
    _reconcile_workspace_assignment(wanted.service_principals)
    _reconcile_group_memberships(wanted.memberships)
    _reconcile_catalog_grants(wanted.catalog_grants)
    message = f"{names.ci_principal} holds client id {report.platform_client_id}"
    return enforce(announce(COMMAND, decision, "identity_bootstrapped", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))


# --- OAuth secrets are DELIBERATELY not created here -------------------------
#
# WHY NOT, GIVEN EVERYTHING ELSE IN THIS FILE IS AUTOMATED
# Databricks returns an OAuth client secret exactly ONCE, in the response body.
# Anything that prints it puts it in terminal scrollback, in shell history, and
# in any log capturing that session. That happened during this project: a secret
# was generated with a bare `databricks api post`, rendered to the terminal, and
# had to be revoked and reissued immediately.
#
# The fix is not "remember to be careful". It is that a secret must never exist
# anywhere a human or a log can see it -- so it is piped from the API straight
# into the secret store, never through a variable, a file, or a screen:
#
#   databricks api post \
#     /api/2.0/accounts/servicePrincipals/<sp-id>/credentials/secrets \
#     -p cscie103 --json '{"lifetime":"7776000s"}' \
#     | python3 -c 'import sys,json; print(json.load(sys.stdin)["secret"], end="")' \
#     | gh secret set DATABRICKS_CLIENT_SECRET
#
# That is a one-time, human-supervised act with a destination, not something a
# reconciliation script should perform. Automating it here would mean this script
# either prints a secret or silently rotates a live credential -- both worse than
# leaving it out.
#
# LIFETIME IS BOUNDED AT 90 DAYS ON PURPOSE. A credential with no expiry is one
# nobody ever rotates; an expiring one forces the rotation path to stay working.
#
# WHAT IS AND IS NOT SECRET
#   applicationId  NOT secret. It is the OAuth client ID and belongs in the repo
#                  and in workflow files, exactly like a username.
#   client secret  Secret. Exists only inside GitHub Actions secrets. Never in
#                  the repo, never in a comment, never in a commit message.
