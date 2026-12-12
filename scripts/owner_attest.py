# scripts/owner_attest.py
"""owner:attest -- the workspace owner's own reading of their groups, recorded (F.205).

WHY. deploy:preflight proves the declared owner is still a workspace admin before a prod deploy,
but the CI principal is shown no user's groups: run 48634405059 read owner_listed 1 and groups []
although every workspace user is in users, so an empty list is membership unseen, not lost. The
owner can always read their own groups, so, signed in as the owner, this records them, and
runs.deploy_preflight accepts the record only for the same host and owner, naming admins, fresh.

THE HOST IS THE ONE THE CLI IS SIGNED IN TO (F.206), read from auth describe, never from
DATABRICKS_HOST: a laptop signed in through a profile leaves it unset, and set, the variable
takes precedence over the profile in unified auth, so requiring it would break the very sign-in
whose reading this records.

Neither the address nor the host is written: only their SHA-256 digests, which the preflight
compares with its own, so the record holds no identity literal outside a declared slot (F.207).
Nothing in the workspace changes; current-user me is a read.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import AwareDatetime, Field, JsonValue, RootModel

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "owner:attest"
SUBJECT = "owner_attest"
POLICY = ROOT / "policies" / "runs" / "owner_attest"
ENTRYPOINT = "data.runs.owner_attest.deny"
RECORD = Path("evidence") / "owner-attestation.json"
# The variable the CI deploy sets; deploy:preflight compares the record's host with it.
HOST = "DATABRICKS_HOST"
ADMINS = "admins"
UNREADABLE = (ValueError, ToolFailedError, ToolOutputUnreadableError)
USAGE = "usage: mise run run owner:attest   (no arguments; signed in as the owner via auth:login)"

Reader = Callable[[tuple[str, ...]], str]


class _Json(RootModel[JsonValue]):
    """Any databricks command's JSON answer, typed at the boundary before a model reads it."""


class _Details(Reading):
    host: str = ""


class _Described(Reading):
    """auth describe -o json: the workspace host the CLI is signed in to."""

    details: _Details = _Details()


class _Group(Reading):
    display: str = ""


class _Me(Reading):
    """current-user me: the signed-in user's name and the groups the workspace shows them."""

    user_name: str = Field(alias="userName")
    groups: tuple[_Group, ...] = ()


class OwnerAttestation(Contract):
    """The owner's own reading of their workspace groups, judged by deploy:preflight (F.205)."""

    host_sha256: str
    owner_sha256: str
    admin: bool
    groups: tuple[str, ...]
    observed_at: AwareDatetime


class OwnerAttestRequest(Contract):
    """What owner:attest observed: whether a host is named, and whether the groups were read."""

    host_set: bool
    readable: bool
    admin: bool | None


def digest(address: str) -> str:
    """An address as the preflight compares it: trimmed, lower-cased, then SHA-256."""
    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()


def _read(argv: tuple[str, ...]) -> str:
    """One read-only databricks command, its JSON answer read through databricks_cli."""
    return cli(_Json, *argv).model_dump_json()


def _now() -> datetime:
    return datetime.now(UTC)


def signed_in_host(read: Reader) -> str:
    """The workspace host the CLI is signed in to, as auth describe names it; empty when unread."""
    try:
        described = _Described.model_validate_json(read(("auth", "describe", "-o", "json")))
    except UNREADABLE:
        return ""
    return described.details.host.rstrip("/")


def observe(host: str, read: Reader, now: datetime) -> OwnerAttestation | None:
    """The signed-in user's groups as the workspace shows them, or None when unread."""
    try:
        me = _Me.model_validate_json(read(("current-user", "me", "-o", "json")))
    except UNREADABLE:
        return None
    groups = tuple(sorted({group.display for group in me.groups} - {""}))
    return OwnerAttestation(
        host_sha256=digest(host.rstrip("/")),
        owner_sha256=digest(me.user_name),
        admin=ADMINS in groups,
        groups=groups,
        observed_at=now,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    read: Reader = _read,
    clock: Callable[[], datetime] = _now,
) -> int:
    """owner:attest -- read the owner's own groups and write evidence/owner-attestation.json."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    host = signed_in_host(read)
    record = observe(host, read, clock()) if host else None
    request = OwnerAttestRequest(
        host_set=bool(host),
        readable=record is not None,
        admin=None if record is None else record.admin,
    )
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data: dict[str, JsonValue] = request.model_dump(mode="json")
    if decision.action != "proceed" or record is None:
        code = refusal_code(decision, "attest_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    message = f"{RECORD}: admin {record.admin} on the signed-in workspace"
    return enforce(announce(COMMAND, decision, "attested", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
