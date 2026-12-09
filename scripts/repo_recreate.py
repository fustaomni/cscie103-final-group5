# scripts/repo_recreate.py
"""repo:recreate: replace the hosted repository with a clean push of its branches and tags (D.636).

WHY: a host keeps each pull request's head in read-only refs no push can change, so commits a
rewrite removed from every branch and tag stay reachable there. Only a new repository under the
same name clears them. It is given the mirror's branches and tags alone, and every setting the
hub declares in contracts/ is applied again: rulesets, outside collaborators and secrets.

OBSERVED, NEVER CONCLUDED: history:scrub's plan over a mirror of origin names what branches and
tags still hold (affected) and what only hidden refs hold (residue); runs.repo_recreate decides,
and nothing on the host changes without --yes.
"""

from __future__ import annotations

import argparse
import getpass
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal, Protocol

import history_scrub
from collaborators_apply import _Declaration, _gh
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from gitenv import git
from history_scrub import GUARDS, Scrub
from nix_remediation import ActionableError
from secrets_set import _declared, _store
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "repo:recreate"
SUBJECT = "repo_recreate"
POLICY = ROOT / "policies" / "runs" / "repo_recreate"
ENTRYPOINT = "data.runs.repo_recreate.deny"
# A CHECKOUT WITH NO ORIGIN IS NEVER MIRRORED (D.649): runs.repo_recreate refuses it by its origin.
NOTHING = Scrub(
    refs=(), affected=(), expected=(), rewritten=(), remaining=(), lost_signatures=(), residue=()
)


class RecreateError(ActionableError):
    """A step on the host failed part way: the steps left are named, never guessed."""

    code = "ERR_REPO_RECREATE_STEP_FAILED"


class Collaborator(Contract):
    """One declared outside collaborator and the permission it is invited at."""

    login: str
    permission: Literal["pull", "triage", "push"]


class Declared(Contract):
    """Every setting the hub declares, which a recreated repository is given again."""

    rulesets: tuple[str, ...]
    collaborators: tuple[Collaborator, ...]
    secrets: tuple[str, ...]


class Recreation(Contract):
    """repo-recreate/v2: what a recreation pushes and applies, and what still blocks it."""

    CONTRACT_ID: ClassVar[str] = "repo-recreate/v2"

    contract: Literal["repo-recreate/v2"] = "repo-recreate/v2"
    checkout: str
    origin: str | None
    affected: tuple[str, ...]
    residue: tuple[str, ...]
    refs: tuple[str, ...]
    declared: Declared
    execute: bool
    invitations: Literal["held", "sent"] = "held"
    invites: tuple[Collaborator, ...] = ()
    # THE gh TOKEN'S SCOPES (D.673): observed only when the recreation would run.
    scopes: tuple[str, ...] = ()


class _RulesetFile(Reading):
    name: str


class Host(Protocol):
    """The hosting service, seen only through the calls a recreation makes."""

    # WHAT THE HOST LAST SAID (D.673): a failed step reports it rather than guessing.
    said: str

    def scopes(self) -> tuple[str, ...]: ...

    def delete(self) -> bool: ...

    def create(self) -> bool: ...

    def push(self, refs: tuple[str, ...]) -> bool: ...

    def ruleset(self, name: str) -> bool: ...

    def collaborator(self, login: str, permission: str) -> bool: ...

    def secret(self, name: str, value: str) -> bool: ...


def _ruleset_paths(root: Path) -> tuple[Path, ...]:
    return tuple(sorted((root / "contracts").glob(GUARDS)))


def _ruleset_name(path: Path) -> str:
    return _RulesetFile.model_validate_json(path.read_text(encoding="utf-8")).name


def declared_settings(root: Path) -> Declared:
    """Every setting contracts/ declares, read through the task that owns each list."""
    text = (root / "contracts" / "collaborators.toml").read_text(encoding="utf-8")
    people = from_document(_Declaration, tomllib.loads(text))
    return Declared(
        rulesets=tuple(_ruleset_name(path) for path in _ruleset_paths(root)),
        collaborators=tuple(
            Collaborator.model_validate({"login": person.github, "permission": person.permission})
            for person in people.collaborators
        ),
        secrets=_declared(root),
    )


def _named(url: str) -> str:
    """OWNER/REPO from an origin URL, https or ssh; empty when it names no GitHub repository."""
    _, found, path = url.partition("github.com")
    return path.lstrip(":/").removesuffix(".git") if found else ""


def _origin(root: Path) -> str | None:
    """The URL the checkout's origin names, or None when it has none."""
    found = git("remote", "get-url", "origin", cwd=root)
    url = found.stdout.strip()
    return url if found.returncode == 0 and url else None


class GhHost:
    """The hub on GitHub through gh and git, pushing from a mirror cut before anything changes."""

    def __init__(self, root: Path, mirrored: Path) -> None:
        self.mirrored = mirrored
        self.rulesets = {_ruleset_name(path): path for path in _ruleset_paths(root)}
        self.url = git("remote", "get-url", "origin", cwd=root).stdout.strip()
        # NAMED IN EVERY CALL (D.649): gh never falls back to the directory it runs in, which for
        # another checkout would be the hub.
        self.name = _named(self.url)
        seen, visibility = _gh(
            "repo", "view", self.name, "--json", "visibility", "--jq", ".visibility"
        )
        if not (self.name and seen):
            raise RecreateError(
                "gh could not read the hosted repository",
                remediation="run gh auth status, then run repo:recreate again",
            )
        self.visibility = visibility.strip().lower()
        self.said = ""

    def _call(self, *args: str) -> bool:
        """gh naming this repository, keeping what it said when it failed (D.673)."""
        done, answer = _gh(*args)
        self.said = "" if done else answer.strip()
        return done

    def scopes(self) -> tuple[str, ...]:
        """The token's scopes, as GitHub's X-OAuth-Scopes header reports them (D.673)."""
        _, answer = _gh("api", "--include", f"repos/{self.name}")
        for line in answer.splitlines():
            key, _, value = line.partition(":")
            if key.strip().lower() == "x-oauth-scopes":
                return tuple(sorted(part.strip() for part in value.split(",") if part.strip()))
        return ()

    def delete(self) -> bool:
        return self._call("repo", "delete", self.name, "--yes")

    def create(self) -> bool:
        return self._call("repo", "create", self.name, f"--{self.visibility}")

    def push(self, refs: tuple[str, ...]) -> bool:
        specs = tuple(f"{ref}:{ref}" for ref in refs)
        pushed = git("push", "--atomic", "--end-of-options", self.url, *specs, cwd=self.mirrored)
        self.said = "" if pushed.returncode == 0 else pushed.stderr.strip()
        return pushed.returncode == 0

    def ruleset(self, name: str) -> bool:
        body = str(self.rulesets[name])
        return self._call("api", "-X", "POST", f"repos/{self.name}/rulesets", "--input", body)

    def collaborator(self, login: str, permission: str) -> bool:
        route = f"repos/{self.name}/collaborators/{login}"
        return self._call("api", "-X", "PUT", route, "-f", f"permission={permission}")

    def secret(self, name: str, value: str) -> bool:
        """gh secret set through the one store secrets:set owns, naming the repository (D.649)."""
        return _store(name, value, self.name)


def _ask(name: str) -> str:
    return getpass.getpass(f"{name} (not echoed): ")


def _must(host: Host, done: bool, step: str) -> None:
    if not done:
        said = f": {host.said}" if host.said else ""
        raise RecreateError(
            f"could not {step}{said}",
            remediation="finish the remaining steps by hand, in the order repo:recreate names",
        )


# HELD UNTIL DECLARED OTHERWISE (D.670): a recreation reapplies rulesets and secrets, but invites
# no one while the hub's contracts/recreate.toml holds invitations, and an absent file holds.
INVITATIONS = ROOT / "contracts" / "recreate.toml"


class Invitations(Contract):
    """recreate/v1: whether a recreation may send the invitations its target declares."""

    CONTRACT_ID: ClassVar[str] = "recreate/v1"

    contract: Literal["recreate/v1"] = "recreate/v1"
    invitations: Literal["held", "sent"]


def _invitations(path: Path) -> Literal["held", "sent"]:
    """The hub's declared invitation state; a missing declaration holds them."""
    if not path.is_file():
        return "held"
    text = path.read_text(encoding="utf-8")
    return from_document(Invitations, tomllib.loads(text)).invitations


def _invites(declared: Declared, invitations: str) -> tuple[Collaborator, ...]:
    """The invitations a recreation sends: none while they are held."""
    return () if invitations == "held" else declared.collaborators


def _recreate(host: Host, observed: Recreation, secret: Callable[[str], str]) -> None:
    """Delete, create, push, then apply every declared setting, stopping at the first failure."""
    _must(host, host.delete(), "delete the hosted repository")
    _must(host, host.create(), "create it again under its own name")
    _must(host, host.push(observed.refs), "push its branches and tags")
    for name in observed.declared.rulesets:
        _must(host, host.ruleset(name), f"create ruleset {name}")
    for person in observed.invites:
        _must(host, host.collaborator(person.login, person.permission), f"invite {person.login}")
    for name in observed.declared.secrets:
        _must(host, host.secret(name, secret(name)), f"store secret {name}")


def main(
    argv: Sequence[str] | None = None,
    *,
    host: Host | None = None,
    plan: Callable[[], Scrub] | None = None,
    declared: Callable[[], Declared] | None = None,
    secret: Callable[[str], str] | None = None,
) -> int:
    """Recreate the hosted repository with --yes, once runs.repo_recreate allows it."""
    parser = argparse.ArgumentParser(prog=COMMAND)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--repo", type=Path, default=None)
    args = parser.parse_args(argv)
    # ANOTHER CHECKOUT, NAMED (D.649): its own contracts, its own origin, the repository it names.
    root = ROOT if args.repo is None else args.repo.resolve()
    origin = _origin(root)
    wanted = (declared or (lambda: declared_settings(root)))()
    invitations = _invitations(INVITATIONS)
    with tempfile.TemporaryDirectory() as scratch:
        mirrored = root
        if plan is not None:
            scrub = plan()
        elif origin is None:
            scrub = NOTHING
        else:
            mirrored = history_scrub.mirror(root, "origin", Path(scratch) / "hub.git")
            scrub = history_scrub.plan(mirrored)
        # THE TOKEN'S SCOPES BEFORE ANY HOST CALL (D.673): read only when it would run.
        acting: Host | None = None
        if args.yes and origin is not None:
            acting = host if host is not None else GhHost(root, mirrored)
        observed = Recreation(
            checkout=str(root),
            origin=origin,
            affected=scrub.affected,
            residue=scrub.residue,
            refs=tuple(ref.name for ref in scrub.refs),
            declared=wanted,
            execute=args.yes,
            invitations=invitations,
            invites=_invites(wanted, invitations),
            scopes=() if acting is None else acting.scopes(),
        )
        found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
        decision = decide(found)
        data = observed.model_dump(mode="json")
        count = len(observed.refs)
        if decision.action != "proceed":
            code = refusal_code(decision, "recreate_refused")
            return enforce(announce(COMMAND, decision, code, reasons(found), data))
        if not args.yes:
            message = (
                f"would recreate with {count} branch(es) and tag(s); --yes runs it, after which "
                "auth:rotate-ci-secret sets the secret it alone owns"
            )
            return enforce(announce(COMMAND, decision, "recreate_planned", message, data))
        _recreate(acting or GhHost(root, mirrored), observed, secret or _ask)
        message = f"recreated with {count} branch(es) and tag(s), every setting applied"
        return enforce(announce(COMMAND, decision, "recreated", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
