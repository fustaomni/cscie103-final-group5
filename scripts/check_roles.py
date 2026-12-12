# scripts/check_roles.py
"""check:roles -- no person is named in a plan or a contract; owners are declared roles (D.539).

A contract names its owner and backup as top-level keys of a TOML file under contracts/; a plan
title names them as a clause, "(owner: <role>, backup: <role>)". Every one must be a role that
contracts/roles.toml declares, so a duty survives whoever held it.

JUDGE EVERYTHING, THEN REPORT: every contract and every title is read before any verdict, so one
fix never reveals the next on a re-run. A missing or malformed registry halts: an absent list of
roles would otherwise read as nothing to check.

ON THE SPINE: roles/v1 is the evidence and runs.roles decides.
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check:roles"
SUBJECT = "roles"
POLICY = ROOT / "policies" / "runs" / "roles"
ENTRYPOINT = "data.runs.roles.deny"
USAGE = "usage: mise run run check:roles"
REGISTRY = Path("contracts") / "roles.toml"
PLAN = Path("context") / "plan.toml"

Named = Literal["owner", "backup"]
# A TITLE'S CLAUSE: "owner: <role>" or "backup: <role>", the role ending at a comma or bracket.
CLAUSE = re.compile(r"\b(owner|backup):\s*([^\s,()]+)")


class Role(Contract):
    """One declared role: an id for a duty, and the duty itself."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    duty: str = Field(min_length=1)


class RoleRegistry(Contract):
    """contracts/roles.toml: the only names an owner or a backup may carry."""

    roles: tuple[Role, ...] = Field(min_length=1)


class Claim(Contract):
    """One owner or backup, named where the rule reads it."""

    where: str
    field: Named
    role: str


class RolesObservation(Contract):
    """roles/v1: the declared roles, and every owner and backup a contract or title names."""

    contract: Literal["roles/v1"] = "roles/v1"
    declared: tuple[str, ...]
    contract_claims: tuple[Claim, ...]
    title_claims: tuple[Claim, ...]


class _Owned(Reading):
    """A contract file read only for its owner and backup: every other key is another rule's."""

    owner: str | None = None
    backup: str | None = None


class _Titled(Reading):
    """One plan step read only for its id and title."""

    id: str
    title: str


class _Plan(Reading):
    """The plan read only for its steps' titles."""

    steps: tuple[_Titled, ...] = ()


def _declared(root: Path) -> tuple[str, ...]:
    text = (root / REGISTRY).read_text(encoding="utf-8")
    # JSON MODE, AS EVERY CONTRACT FILE IS READ: strict refuses a list for a tuple from Python.
    registry = from_document(RoleRegistry, tomllib.loads(text))
    return tuple(sorted(role.id for role in registry.roles))


def _contract_claims(root: Path) -> tuple[Claim, ...]:
    """Every top-level owner and backup of every TOML contract, in path order."""
    found: list[Claim] = []
    for path in sorted((root / "contracts").rglob("*.toml")):
        # STRAIGHT INTO A MODEL (C.19): the document is never held as a raw dict.
        owned = from_document(_Owned, tomllib.loads(path.read_text(encoding="utf-8")))
        where = path.relative_to(root).as_posix()
        claims: tuple[tuple[Named, str | None], ...] = (
            ("owner", owned.owner),
            ("backup", owned.backup),
        )
        for name, role in claims:
            if role is not None:
                found.append(Claim(where=where, field=name, role=role))
    return tuple(found)


def _title_claims(root: Path) -> tuple[Claim, ...]:
    """Every owner and backup clause of every plan title, validated at the boundary."""
    plan = from_document(_Plan, tomllib.loads((root / PLAN).read_text(encoding="utf-8")))
    found: list[Claim] = []
    for step in plan.steps:
        for name, role in CLAUSE.findall(step.title):
            named = {"where": step.id, "field": name, "role": role}
            found.append(from_document(Claim, named))
    return tuple(found)


def observe(root: Path) -> RolesObservation:
    """The registry, every contract and every title read before any verdict."""
    return RolesObservation(
        declared=_declared(root),
        contract_claims=_contract_claims(root),
        title_claims=_title_claims(root),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """check:roles: observed, judged by runs.roles, reported in one pass."""
    if list(sys.argv[1:] if argv is None else argv):
        rejected = schema_verdict(SUBJECT, RolesObservation, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        observed = observe(root)
    except (OSError, ValueError) as unreadable:
        reason = f"the evidence could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    data = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "roles_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    named = len(observed.contract_claims) + len(observed.title_claims)
    declared = len(observed.declared)
    message = f"{declared} role(s) declared; {named} owner or backup named, each a declared role"
    return enforce(announce(COMMAND, decision, "roles_declared", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
