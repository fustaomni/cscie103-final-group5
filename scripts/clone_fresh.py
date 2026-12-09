# scripts/clone_fresh.py
"""clone:fresh -- a fresh clone of the hub from origin, beside the old checkout (D.634).

A checkout from before a history rewrite keeps the old commits in its object store, and git
will not fast-forward it to the rewritten develop. The repair is a new clone over git's own
transport (--no-local), never a local copy that hardlinks or borrows the old objects, into a
directory that does not exist yet. clone-request/v1 is judged by runs.clone_fresh before git
runs, so a refusal leaves nothing behind. The clone is then trusted and set up exactly as a
new worktree is (worktree.provision, D.427), unless --no-setup is given.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from nix_remediation import ActionableError
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code
from worktree import provision

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "clone_fresh"
POLICY = ROOT / "policies" / "runs" / "clone_fresh"
ENTRYPOINT = "data.runs.clone_fresh.deny"
SOURCE = "clone:fresh"
# THE BRANCH A CLONE FOR WORK LANDS ON (D.638), whatever the host names as its default:
# every lane is cut from origin/develop. D.485 will define the protected branches once.
INTEGRATION = "develop"


class CloneError(ActionableError):
    """clone:fresh could not read its origin, clone it, or set the clone up."""

    code = "ERR_CLONE_FRESH_UNOBSERVED"


class CloneRequest(Contract):
    """clone-request/v1: where a fresh clone comes from and goes, observed before git runs."""

    CONTRACT_ID: ClassVar[str] = "clone-request/v1"

    contract: Literal["clone-request/v1"] = "clone-request/v1"
    origin: str
    into: str
    into_exists: bool


def origin_of(repo: Path) -> str:
    """The URL this checkout's origin names, which a fresh clone comes from by default."""
    found = git("remote", "get-url", "origin", cwd=repo)
    if found.returncode != 0:
        raise CloneError(
            f"{repo} names no origin: {found.stderr.strip()}",
            remediation="name the repository to clone with --origin",
        )
    return found.stdout.strip()


def observe(origin: str, into: Path) -> CloneRequest:
    """The request as it stands: an existing path, even a dangling link, counts as taken."""
    taken = into.exists() or into.is_symlink()
    return CloneRequest(origin=origin, into=str(into), into_exists=taken)


def verdict(request: CloneRequest) -> tuple[Decision, str]:
    """runs.clone_fresh's decision on a clone request, and its reasons in words."""
    judged = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    return decide(judged), reasons(judged)


def clone(origin: str, into: Path) -> None:
    """Clone over git's transport, so no object is hardlinked or borrowed from a local copy."""
    done = git(
        "clone",
        "--no-local",
        "--branch",
        INTEGRATION,
        "--origin",
        "origin",
        "--",
        origin,
        str(into),
        cwd=ROOT,
    )
    if done.returncode != 0:
        raise CloneError(
            f"git clone of {origin} failed: {done.stderr.strip()}",
            remediation="check that origin is reachable, then run clone:fresh again",
        )


def main(argv: Sequence[str] | None = None) -> int:
    """clone:fresh --into PATH [--origin URL] [--no-setup] -- refuses a path that exists."""
    parser = argparse.ArgumentParser(prog=SOURCE)
    parser.add_argument("--into", type=Path, required=True)
    parser.add_argument("--origin", default=None)
    parser.add_argument("--no-setup", action="store_true")
    args = parser.parse_args(argv)
    origin = args.origin or origin_of(ROOT)
    into = args.into.absolute()
    request = observe(origin, into)
    decision, said = verdict(request)
    data = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "clone_refused")
        return enforce(announce(SOURCE, decision, code, said, data))
    clone(origin, into)
    if args.no_setup:
        message = f"cloned {origin} into {into}; setup was not asked for"
        return enforce(announce(SOURCE, decision, "cloned", message, data))
    untrusted, ready = provision(into)
    if untrusted or not ready:
        raise CloneError(
            f"cloned into {into}, but it is not usable: untrusted {untrusted or 'none'}",
            remediation=f"fix setup in {into}, or delete it and run clone:fresh again",
        )
    message = f"cloned {origin} into {into}, trusted and set up"
    return enforce(announce(SOURCE, decision, "cloned", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
