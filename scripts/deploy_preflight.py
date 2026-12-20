# scripts/deploy_preflight.py
"""deploy:preflight <target> -- judge a deploy before bundle deploy runs (F.181).

A PROD DEPLOY THAT CANNOT FAIL ON INPUT. bundle plan -t prod once stopped on an unset variable,
deploy.yml supplied one of the variables databricks.yml declares without a default, and the only
dashboards read a teammate's dev schema. So before deploying, this reads what the deploy would
use and runs.deploy_preflight judges it: every variable without a default is supplied by
deploy.yml and set in the environment, the dashboard is a bundle resource rather than a typed id,
the JSON plan acts only on resources this bundle declares and creates no name a workspace object
already holds, and the declared account owner is still a workspace admin.

READ-ONLY. Every workspace call is a plan, a validate or a list; nothing in the workspace changes.
The owner's address comes from BUNDLE_VAR_owner_email, a secret, and is never printed.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import Field, JsonValue, RootModel

from bundle import observe, plan_command
from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from owner_attest import HOST, RECORD, OwnerAttestation, digest
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "deploy:preflight"
SUBJECT = "deploy_preflight"
POLICY = ROOT / "policies" / "runs" / "deploy_preflight"
ENTRYPOINT = "data.runs.deploy_preflight.deny"
USAGE = "usage: mise run run deploy:preflight <target>   e.g. prod"
WORKFLOW = Path(".github") / "workflows" / "deploy.yml"
# F.181, F.236: a variable counts as supplied only on the step that deploys, or on its job.
PREFIX = "BUNDLE_VAR_"
DEPLOYS = "bundle:deploy"
OWNER = "BUNDLE_VAR_owner_email"
ADMINS = "admins"
# Each kind a create could collide on: its bundle type, the field naming it in the resolved
# bundle, the list command, and the path to the same name in each listed item.
NAMED: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("jobs", "name", ("jobs", "list"), ("settings", "name")),
    ("pipelines", "name", ("pipelines", "list-pipelines"), ("name",)),
    ("dashboards", "display_name", ("lakeview", "list"), ("display_name",)),
)
UNTOUCHED = frozenset({"skip", "delete"})
UNREADABLE = (OSError, ValueError, yaml.YAMLError, ToolFailedError, ToolOutputUnreadableError)

Reader = Callable[[tuple[str, ...]], str]


class _Section(Reading):
    resources: dict[str, dict[str, JsonValue] | None] = Field(default_factory=dict)


class _Config(Reading):
    """One bundle file: what it includes, the resources it declares, and each target's own."""

    include: tuple[str, ...] = ()
    resources: dict[str, dict[str, JsonValue] | None] = Field(default_factory=dict)
    targets: dict[str, _Section | None] = Field(default_factory=dict)
    variables: dict[str, JsonValue] = Field(default_factory=dict)


class _Action(Reading):
    action: str


class _Plan(Reading):
    """bundle plan -o json, kept to each resource key and the action planned for it."""

    plan: dict[str, _Action] = Field(default_factory=dict)


class _Resolved(Reading):
    """bundle validate -o json: each resource as the target resolves it."""

    resources: dict[str, dict[str, dict[str, JsonValue]]] = Field(default_factory=dict)


class _Listing(RootModel[tuple[dict[str, JsonValue], ...]]):
    """A CLI list command's JSON answer: one object per item."""


class _Json(RootModel[JsonValue]):
    """Any databricks command's JSON answer, typed at the boundary before a model reads it."""


class PreflightRequest(Contract):
    """What deploy:preflight observed before a deploy: facts only, judged by policy (F.181)."""

    target: str
    target_declared: bool
    required: tuple[str, ...]
    supplied: tuple[str, ...]
    unset: tuple[str, ...]
    dashboards: tuple[str, ...]
    typed_dashboard_ids: tuple[str, ...]
    foreign: tuple[str, ...]
    taken: tuple[str, ...]
    owner_declared: bool
    owner_admin: bool | None
    owner_listed: int | None = None
    owner_groups: tuple[str, ...] = ()
    attested_host: bool | None = None
    attested_owner: bool | None = None
    attested_admin: bool | None = None
    attested_age_hours: float | None = None


def _read(argv: tuple[str, ...]) -> str:
    """One read-only databricks command, its JSON answer read through databricks_cli."""
    return cli(_Json, *argv).model_dump_json()


def _config(path: Path) -> _Config:
    return _Config.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def declared(root: Path, target: str) -> dict[str, tuple[str, ...]]:
    """Every resource key the bundle declares for the target, by type, across its includes."""
    top = _config(root / "databricks.yml")
    files = [top, *(_config(one) for pattern in top.include for one in sorted(root.glob(pattern)))]
    section = top.targets.get(target)
    sections = [one.resources for one in files] + [section.resources if section else {}]
    found: dict[str, list[str]] = {}
    for resources in sections:
        for kind, keys in resources.items():
            found.setdefault(kind, []).extend(keys or {})
    return {kind: tuple(sorted(set(keys))) for kind, keys in found.items()}


class _DeployStep(Reading):
    run: str | None = None
    env: dict[str, JsonValue] = Field(default_factory=dict)


class _DeployJob(Reading):
    env: dict[str, JsonValue] = Field(default_factory=dict)
    steps: tuple[_DeployStep, ...] = ()


class _DeployWorkflow(Reading):
    jobs: dict[str, _DeployJob] = Field(default_factory=dict)


def supplied(root: Path) -> tuple[str, ...]:
    """Each variable deploy.yml supplies as BUNDLE_VAR_<name> to the step that deploys.

    Read from the step that runs bundle:deploy and its job's env, never from the file as a whole,
    so a variable another step carries, such as the compose step's (F.236), never stands in for
    one the deploy lost (F.181).
    """
    text = (root / WORKFLOW).read_text(encoding="utf-8")
    workflow = _DeployWorkflow.model_validate(yaml.safe_load(text))
    names = {
        key
        for job in workflow.jobs.values()
        for step in job.steps
        if DEPLOYS in (step.run or "")
        for key in (*job.env, *step.env)
    }
    return tuple(sorted(name.removeprefix(PREFIX) for name in names if name.startswith(PREFIX)))


def static(root: Path, target: str, environ: Mapping[str, str]) -> PreflightRequest:
    """Everything judged from the checkout and the environment, before any workspace call."""
    required = observe(root, "deploy", target, None, {})
    present = observe(root, "deploy", target, None, environ)
    variables = _config(root / "databricks.yml").variables
    return PreflightRequest(
        target=target,
        target_declared=required.target_declared,
        required=required.unset,
        supplied=supplied(root),
        unset=present.unset,
        dashboards=declared(root, target).get("dashboards", ()),
        typed_dashboard_ids=tuple(sorted(name for name in variables if "dashboard" in name)),
        foreign=(),
        taken=(),
        owner_declared=bool(environ.get(OWNER)),
        owner_admin=None,
    )


def _items(read: Reader, argv: tuple[str, ...]) -> tuple[dict[str, JsonValue], ...]:
    return _Listing.model_validate_json(read((*argv, "-o", "json"))).root


def _at(item: Mapping[str, JsonValue], path: Sequence[str]) -> str:
    value: JsonValue = dict(item)
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, str) else ""


# A GRANT BELONGS TO WHAT IT GRANTS ON (F.226): the direct engine plans a schema's or volume's
# grants under <resource>.grants, a key no declaration names, so each declared key owns these.
CHILDREN = frozenset(("grants", "permissions"))


def foreign(
    changes: Sequence[tuple[str, str]], keys: Mapping[str, Sequence[str]]
) -> tuple[str, ...]:
    """Plan keys acted on that the bundle does not declare: resources it did not create."""
    ours = {f"resources.{kind}.{key}" for kind, names in keys.items() for key in names}
    ours |= {f"{key}.{child}" for key in tuple(ours) for child in CHILDREN}
    acted = (key for key, action in changes if action not in UNTOUCHED)
    return tuple(sorted(key for key in acted if key not in ours))


def taken(changes: Sequence[tuple[str, str]], resolved: _Resolved, read: Reader) -> tuple[str, ...]:
    """Names a planned create would take that a workspace object already holds."""
    creates = {key for key, action in changes if action == "create"}
    held: list[str] = []
    for kind, field, argv, path in NAMED:
        wanted = {
            _at(spec, (field,))
            for key, spec in resolved.resources.get(kind, {}).items()
            if f"resources.{kind}.{key}" in creates
        } - {""}
        if wanted:
            names = {_at(item, path) for item in _items(read, argv)}
            held.extend(sorted(wanted & names))
    return tuple(held)


def _groups(user: Mapping[str, JsonValue]) -> list[str]:
    listed = user.get("groups")
    rows = listed if isinstance(listed, list) else []
    return [_at(row, ("display",)) for row in rows if isinstance(row, dict)]


def owner_seen(owner: str, read: Reader) -> tuple[int, tuple[str, ...]]:
    """How many users hold the declared owner's address, and the groups shown for them (F.203)."""
    query = ("users", "list", "--filter", f"userName eq '{owner}'", "--attributes", "groups")
    users = _items(read, query)
    return len(users), tuple(sorted({group for user in users for group in _groups(user)} - {""}))


def attestation(
    root: Path, request: PreflightRequest, owner: str, host: str, now: datetime
) -> PreflightRequest:
    """The owner's own committed record, compared with this deploy's host and owner (F.205)."""
    path = root / RECORD
    if not path.is_file():
        return request
    record = OwnerAttestation.model_validate_json(path.read_text(encoding="utf-8"))
    return request.model_copy(
        update={
            "attested_host": bool(host) and record.host_sha256 == digest(host.rstrip("/")),
            "attested_owner": record.owner_sha256 == digest(owner),
            "attested_admin": record.admin,
            "attested_age_hours": round((now - record.observed_at).total_seconds() / 3600, 3),
        }
    )


def _now() -> datetime:
    return datetime.now(UTC)


def live(root: Path, request: PreflightRequest, owner: str, read: Reader) -> PreflightRequest:
    """The plan, the resolved bundle and the owner's groups, read from the workspace."""
    target = request.target
    plan = _Plan.model_validate_json(read(plan_command(target)[1:]))
    changes = [(key, entry.action) for key, entry in plan.plan.items()]
    validated = read(("bundle", "validate", "-t", target, "-o", "json"))
    resolved = _Resolved.model_validate_json(validated)
    listed: int | None = None
    groups: tuple[str, ...] = ()
    if owner:
        listed, groups = owner_seen(owner, read)
    return request.model_copy(
        update={
            "foreign": foreign(changes, declared(root, target)),
            "taken": taken(changes, resolved, read),
            "owner_listed": listed,
            "owner_groups": groups,
            "owner_admin": ADMINS in groups if owner else None,
        }
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    environ: Mapping[str, str] | None = None,
    read: Reader = _read,
    clock: Callable[[], datetime] = _now,
) -> int:
    """deploy:preflight <target> -- observe the checkout, then the workspace, then judge."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    env = os.environ if environ is None else environ
    try:
        request = static(root, args[0], env)
        if request.target_declared and not request.unset:
            request = live(root, request, env.get(OWNER, ""), read)
            if env.get(OWNER, ""):
                request = attestation(root, request, env[OWNER], env.get(HOST, ""), clock())
    except UNREADABLE as unread:
        reason = f"the deploy could not be read: {unread}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "preflight_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    message = f"{request.target}: every input supplied, plan judged, owner still admin"
    return enforce(announce(COMMAND, decision, "preflight_passed", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
