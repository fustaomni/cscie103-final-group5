# scripts/collaborators_apply.py
"""collaborators:apply [--yes] reconciles a repository's outside collaborators (D.510).

Classmates join a group repository as outside collaborators: an organization's base role
applies to its members, never to outside collaborators, so a member of an organization whose
base role is read could read every private repository it owns. Outside collaborators are
managed one repository at a time, so who may write here is declared once, in
contracts/collaborators.toml, and changed by review. This compares that list with the outside
collaborators and open invitations GitHub reports through gh at the bounded runner: a declared
user with neither is invited at the declared permission, an expired invitation counts as none,
and an undeclared collaborator is reported for removal, never removed here. runs.collaborators
_apply refuses admin and maintain. A DRY RUN UNLESS --yes.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from library_errors import ToolFailedError
from plan_read import API_VERSION, GH_DEADLINE
from project_identity import load
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "collaborators:apply"
SUBJECT = "collaborators_apply"
POLICY = ROOT / "policies" / "runs" / "collaborators_apply"
ENTRYPOINT = "data.runs.collaborators_apply.deny"
USAGE = "usage: mise run run collaborators:apply [--yes]"
DECLARED = ROOT / "contracts" / "collaborators.toml"
GITHUB = "https://github.com/"
# GitHub returns a JSON array; wrapping it lets a model validate it with no raw parse.
WRAPPED = "{items: .}"
# PER_PAGE IS GITHUB'S MAXIMUM, so a full page may be a truncated one: refused, never reasoned on.
PER_PAGE = 100

Permission = Literal["pull", "triage", "push", "maintain", "admin"]


class Declared(Contract):
    """One collaborator the project declares: a GitHub username and the permission it holds."""

    github: str
    permission: Permission


class Present(Contract):
    """One outside collaborator GitHub reports, or a pending invitation to one."""

    github: str
    permission: str
    pending: bool


class Inventory(Contract):
    """The declared list beside what GitHub reports for the repository."""

    declared: tuple[Declared, ...]
    present: tuple[Present, ...]


class ApplyRequest(Contract):
    """collaborators-request/v1: the declared list and what it proposes, judged by policy."""

    CONTRACT_ID: ClassVar[str] = "collaborators-request/v1"

    contract: Literal["collaborators-request/v1"] = "collaborators-request/v1"
    declared: tuple[Declared, ...]
    invitations: tuple[str, ...]
    removals: tuple[str, ...]
    execute: bool


class _Declaration(Reading):
    contract: Literal["collaborators/v1"]
    collaborators: tuple[Declared, ...] = ()


class _User(Reading):
    login: str


class _Collaborator(Reading):
    login: str
    role_name: str = ""


class _Collaborators(Reading):
    items: tuple[_Collaborator, ...]


class _Invitation(Reading):
    invitee: _User | None = None
    permissions: str = ""
    expired: bool = False


class _Invitations(Reading):
    items: tuple[_Invitation, ...]


def _gh(*args: str) -> tuple[bool, str]:
    """gh at the bounded runner: whether it exited 0 in time, and its stdout, or its stderr."""
    done = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = isinstance(done.termination, Exited) and done.termination.code == 0
    # WHAT gh SAID WHEN IT FAILED (D.673): its stderr, so a refusal can name the reason.
    return ended, done.stdout if ended else done.stderr


def _listed(path: str) -> str:
    """One GitHub list, wrapped as {items: [...]}; a call that fails is an error, never empty."""
    header = f"X-GitHub-Api-Version: {API_VERSION}"
    reached, out = _gh("api", "-H", header, path, "--jq", WRAPPED)
    if not reached:
        raise ToolFailedError(
            f"gh api {path} did not answer",
            remediation="Run gh auth status, then collaborators:apply again.",
            tool="gh",
        )
    return out


def _repository() -> str:
    return load(ROOT).repository.removeprefix(GITHUB)


def observed() -> Inventory:
    """The declared list beside GitHub's outside collaborators and open invitations."""
    text = DECLARED.read_text(encoding="utf-8")
    declared = from_document(_Declaration, tomllib.loads(text)).collaborators
    name = _repository()
    outside = _Collaborators.model_validate_json(
        _listed(f"repos/{name}/collaborators?affiliation=outside&per_page={PER_PAGE}")
    ).items
    invited = _Invitations.model_validate_json(
        _listed(f"repos/{name}/invitations?per_page={PER_PAGE}")
    ).items
    if PER_PAGE in (len(outside), len(invited)):
        raise ToolFailedError(
            f"GitHub returned a full page of {PER_PAGE}, so the list may be truncated",
            remediation="Page through the collaborators and invitations before applying.",
            tool="gh",
        )
    present = tuple(
        Present(github=one.login, permission=one.role_name, pending=False) for one in outside
    )
    pending = tuple(
        Present(github=one.invitee.login, permission=one.permissions, pending=True)
        for one in invited
        if one.invitee is not None and not one.expired
    )
    return Inventory(declared=declared, present=(*present, *pending))


def send_invitation(wanted: Declared) -> bool:
    """PUT the collaborator at the declared permission; GitHub sends the invitation."""
    path = f"repos/{_repository()}/collaborators/{wanted.github}"
    header = f"X-GitHub-Api-Version: {API_VERSION}"
    permission = f"permission={wanted.permission}"
    sent, _ = _gh("api", "-X", "PUT", "-H", header, path, "-f", permission)
    return sent


def main(
    argv: Sequence[str] | None = None,
    *,
    observe: Callable[[], Inventory] | None = None,
    invite: Callable[[Declared], bool] | None = None,
) -> int:
    """collaborators:apply [--yes] -- observe, propose, judge, then report or invite."""
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg != "--yes" for arg in args):
        rejected = schema_verdict(SUBJECT, ApplyRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    execute = "--yes" in args
    try:
        inventory = (observe or observed)()
    except (OSError, ValueError, ToolFailedError) as unreadable:
        reason = f"the collaborators could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    # LOGINS COMPARED EXACTLY, as GitHub reports them: a declared spelling that differs shows
    # as an invitation and a removal report, visible in review, and re-adding is a no-op.
    held = {one.github for one in inventory.present}
    named = {one.github for one in inventory.declared}
    to_invite = tuple(one for one in inventory.declared if one.github not in held)
    removals = tuple(
        sorted(
            one.github for one in inventory.present if not one.pending and one.github not in named
        )
    )
    request = ApplyRequest(
        declared=inventory.declared,
        invitations=tuple(one.github for one in to_invite),
        removals=removals,
        execute=execute,
    )
    observation = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "collaborators_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observation))
    if not to_invite and not removals:
        message = "nothing to invite or report"
        return enforce(announce(COMMAND, decision, "applied", message, observation))
    names = ", ".join(request.invitations) or "nobody"
    report = (
        f"; not declared, remove by hand if no longer wanted: {', '.join(removals)}"
        if removals
        else ""
    )
    if not execute:
        message = f"would invite {names}{report}; run with --yes to invite"
        return enforce(announce(COMMAND, decision, "apply_planned", message, observation))
    failed = [one.github for one in to_invite if not (invite or send_invitation)(one)]
    if failed:
        reason = f"GitHub did not take the invitation for {', '.join(failed)}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "invitation_incomplete", reason, observation))
    message = f"invited {names}{report}"
    return enforce(announce(COMMAND, decision, "applied", message, observation))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
