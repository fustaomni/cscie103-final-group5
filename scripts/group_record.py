# scripts/group_record.py
"""Enforce G.4: the coordinator and every member's role are recorded.

The timeline names a coordinator (the rubric's group leader) with every member's role,
agreed in the channel and on the Group Information form. contracts/group.toml records the
coordinator and its backup by role, never by name, and contracts/roles.toml declares the
six roles. A record whose coordinator or backup is no declared role, whose backup is the
coordinator, that misses an agreement, or whose team lacks a role is refused before merge.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "group"
POLICY = ROOT / "policies" / "runs" / "group"
ENTRYPOINT = "data.runs.group.deny"
DECLARATION = "contracts/group.toml"
ROLES = "contracts/roles.toml"
COMMAND = "group-record:gate"


class GroupRecord(Contract):
    """The recorded coordinator, its backup and where it was agreed, beside the roles."""

    CONTRACT_ID: ClassVar[str] = "group/v1"
    contract: Literal["group/v1"]
    coordinator: str = Field(min_length=1)
    backup: str = Field(min_length=1)
    agreed_in: tuple[str, ...] = Field(min_length=1)
    roles: tuple[str, ...] = Field(min_length=1)


class _Role(Reading):
    id: str


class _Roles(Reading):
    roles: tuple[_Role, ...]


class _Record(Reading):
    contract: str
    coordinator: str
    backup: str
    agreed_in: tuple[str, ...]


def observe(root: Path = ROOT) -> GroupRecord:
    """Read the record and the declared role ids, validated at the boundary."""
    record = from_document(_Record, tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")))
    declared = from_document(_Roles, tomllib.loads((root / ROLES).read_text(encoding="utf-8")))
    roles = [one.id for one in declared.roles]
    return from_document(GroupRecord, {**record.model_dump(mode="json"), "roles": roles})


def judge(observed: GroupRecord) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GroupRecord, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "record_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed group record, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError, KeyError, TypeError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "record_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "the coordinator and every member's role are recorded"
    return enforce(announce(COMMAND, decision, "record_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
