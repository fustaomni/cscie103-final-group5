"""Check out another repository at a pinned commit, read-only, as evidence (A.28).

READ AT A COMMIT, NEVER A BRANCH. A port reads its upstream at the exact commit it names: a
complete lowercase 40-character SHA, since an abbreviation is ambiguous and a branch moves. The
repository is cloned blobless into .artifacts/upstream/<name>-<sha12>-<source8>, named by a digest
of its normalized source so two sources sharing a name never share a clone, and an existing clone is
reused only once its origin reads back as that source (A.184), where evidence lives and
git does not look, checked out detached at that commit, and HEAD is verified to equal it. A
commit the repository does not hold is refused by name. Nothing in this repository changes, and
every Git call goes through gitenv's scrubbed environment.

ITS TREE IS LISTED AT THE SAME COMMIT (A.113). Given pathspecs, the checkout is verified exactly
as above, then every path under them in the tree at the commit, never HEAD, is listed from tree
objects alone, which the blobless clone already holds, so no blob is fetched. A pathspec is a
literal path, as git ls-tree reads it, so one matching nothing, a wildcard included, is refused
by name rather than vanishing from the answer (A.182).
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git, scrubbed_env
from library_errors import PreconditionError, ToolFailedError, ToolOutputUnreadableError
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / ".artifacts" / "upstream"
FULL_SHA = re.compile(r"[0-9a-f]{40}")
USAGE = "usage: upstream.py <repository-url-or-path> <full-commit-sha> [pathspec...]"
TIP_USAGE = "upstream:tip <repository-url-or-path> <branch>"
CHECKOUT_COMMAND = "upstream:checkout"
TIP_COMMAND = "upstream:tip"
SUBJECT = "upstream"
POLICY = ROOT / "policies" / "runs" / "upstream"
ENTRYPOINT = "data.runs.upstream.deny"


def normalized(source: str) -> str:
    """A source as git records it, without a trailing slash or .git: one repository, one name."""
    return source.strip().rstrip("/").removesuffix(".git")


def location(source: str, commit: str, root: Path = EVIDENCE) -> Path:
    """Where source at commit lives: its name, the commit and a digest of the source (A.184)."""
    canonical = normalized(source)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]
    return root / f"{Path(canonical).name}-{commit[:12]}-{digest}"


# A REMOTE NAMES ITS OWN LOCATION (D.334): a URL with a scheme, or git's scp form host:path.
REMOTE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|[^/]+:)")


def resolved(source: str, base: Path | None = None) -> str:
    """A relative local source read from the checkout's root, as contracts/siblings.toml declares.

    git resolves a relative source against the directory clone runs in, and the clone runs in the
    evidence directory, so a declared path is made absolute first (D.334). A remote and an
    absolute path are returned unchanged. The root is read when called, never when defined.
    """
    if REMOTE.match(source) or Path(source).is_absolute():
        return source
    return str(((ROOT if base is None else base) / source).resolve())


def checkout(source: str, commit: str, root: Path = EVIDENCE) -> Path:
    """The checkout of source at commit, created once and verified every time."""
    source = resolved(source)
    if not FULL_SHA.fullmatch(commit):
        raise PreconditionError(
            f"{commit!r}: a pinned commit must be a full 40-character SHA",
            remediation="name the full commit; resolve a branch to one with upstream:tip",
        )
    target = location(source, commit, root)
    if not target.exists():
        root.mkdir(parents=True, exist_ok=True)
        clone = ("clone", "--quiet", "--filter=blob:none", "--no-checkout", source, str(target))
        cloned = git(*clone, cwd=root)
        if cloned.returncode != 0:
            raise ToolFailedError(
                f"clone of {source} failed: {cloned.stderr.strip()}",
                remediation="check the source is reachable and readable by this user",
            )
        detach = ("-c", "advice.detachedHead=false", "checkout", "--quiet", commit)
        checked = git(*detach, cwd=target)
        if checked.returncode != 0:
            raise PreconditionError(
                f"{commit} is not in {source}: {checked.stderr.strip()}",
                remediation="name a commit the source holds",
            )
    origin = git("remote", "get-url", "origin", cwd=target)
    found = origin.stdout.strip() if origin.returncode == 0 else "no origin"
    if normalized(found) != normalized(source):
        raise PreconditionError(
            f"{target} was cloned from {found}, not {source}; remove it",
            remediation="remove that checkout, then check out again",
        )
    head = git("rev-parse", "HEAD", cwd=target)
    if head.returncode != 0 or head.stdout.strip() != commit:
        raise PreconditionError(
            f"{target} is not at {commit}; remove it and check out again",
            remediation="remove that checkout, then check out again",
        )
    return target


def _matches(pathspec: str, paths: tuple[str, ...]) -> bool:
    """A literal pathspec matches itself or anything beneath it; '.' matches anything (A.182)."""
    prefix = pathspec.rstrip("/")
    if prefix in ("", "."):
        return bool(paths)
    return any(path == prefix or path.startswith(f"{prefix}/") for path in paths)


def tree(
    source: str, commit: str, pathspecs: tuple[str, ...], root: Path = EVIDENCE
) -> tuple[str, ...]:
    """Every path under pathspecs at commit, the checkout verified first, from trees alone."""
    target = checkout(source, commit, root)
    listed = git(
        "ls-tree",
        "-r",
        "-z",
        "--name-only",
        "--end-of-options",
        commit,
        "--",
        *pathspecs,
        cwd=target,
    )
    if listed.returncode != 0:
        raise ToolFailedError(
            f"cannot list {commit} in {target}: {listed.stderr.strip()}",
            remediation="remove that checkout, then check out again",
        )
    paths = tuple(sorted(path for path in listed.stdout.split("\0") if path))
    unmatched = [spec for spec in pathspecs if not _matches(spec, paths)]
    if unmatched:
        named = ", ".join(unmatched)
        raise PreconditionError(
            f"{named}: nothing at {commit} matches; pathspecs are literal paths",
            remediation="name literal paths that exist at that commit",
        )
    return paths


def blobs(source: str, commit: str, root: Path = EVIDENCE) -> dict[str, str]:
    """Every file's blob id at commit, the checkout verified first, from trees alone (A.114)."""
    target = checkout(source, commit, root)
    listed = git("ls-tree", "-r", "-z", "--end-of-options", commit, cwd=target)
    if listed.returncode != 0:
        raise ToolFailedError(
            f"cannot list {commit} in {target}: {listed.stderr.strip()}",
            remediation="remove that checkout, then check out again",
        )
    found: dict[str, str] = {}
    for record in listed.stdout.split("\0"):
        if record:
            meta, _, path = record.partition("\t")
            found[path] = meta.split()[2]
    return found


# NO TERMINAL, NO STDIN, A DEADLINE (A.204). gitenv.git scrubs routing variables only, so a
# remote that asks for credentials would prompt and an unanswering one would hang; these are
# the variables every recorded command here exports, and they belong in gitenv (A.150, A.197).
NON_INTERACTIVE = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "",
    "SSH_ASKPASS": "",
    "SSH_ASKPASS_REQUIRE": "never",
    "GCM_INTERACTIVE": "never",
    "GCM_GUI_PROMPT": "false",
}
TIP_SECONDS = 60


def tip(source: str, branch: str) -> str:
    """The full commit source's branch points at, by ls-remote, without cloning (A.204).

    A read is pinned to a commit, never a branch, so the branch is resolved first and the
    resolution is what the run records. ls-remote matches patterns, so its lines are kept only
    when the ref is exactly refs/heads/<branch>: a tag, or a longer branch ending in the same
    name, never passes. --exit-code tells a source without that branch (2) from one git could
    not read (any other failure). An option-shaped argument never reaches git.
    """
    for value in (source, branch):
        if value.startswith("-"):
            raise PreconditionError(
                f"{value!r}: an option-shaped argument is refused",
                remediation="name a source and a branch, neither starting with -",
            )
    ref = f"refs/heads/{branch}"
    command = ["git", "ls-remote", "--exit-code", "--end-of-options", source, ref]
    try:
        done = subprocess.run(
            command,
            env=scrubbed_env() | NON_INTERACTIVE,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=TIP_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ToolFailedError(
            f"{source} did not answer within {TIP_SECONDS}s",
            remediation="check the network and the source's address, then try again",
        ) from None
    if done.returncode == 2:
        raise PreconditionError(
            f"{source} has no branch {branch!r}",
            remediation="name a branch the source has",
        )
    if done.returncode != 0:
        raise ToolFailedError(
            f"{source} cannot be read: {done.stderr.strip()}",
            remediation="check the source is reachable and readable by this user",
        )
    exact = []
    for line in done.stdout.splitlines():
        commit, _, name = line.partition("\t")
        if name == ref:
            exact.append(commit)
    if len(exact) != 1 or not FULL_SHA.fullmatch(exact[0]):
        raise ToolOutputUnreadableError(
            f"{source} gave no single commit for {ref}: {exact}",
            remediation="name the branch exactly, as refs/heads/<branch> holds it",
        )
    return exact[0]


class UpstreamRequest(Contract):
    """upstream-request/v1: a read of another repository as named, before git is asked."""

    contract: Literal["upstream-request/v1"] = "upstream-request/v1"
    mode: Literal["tip", "checkout", "tree"]
    source: str
    ref: str
    pathspecs: tuple[str, ...]


def main() -> int:
    """upstream:tip and upstream:checkout, each judged on the spine before git is asked."""
    match sys.argv[1:]:
        case ["--tip", source, branch]:
            asked = UpstreamRequest(mode="tip", source=source, ref=branch, pathspecs=())
        case ["--tip", *_]:
            # A TIP REQUEST IS ANSWERED AS ONE (D.375): with any other length it fell through to
            # the checkout cases below, which read --tip itself as the source to check out.
            usage = f"usage: {TIP_USAGE}  (got {sys.argv[1:]})"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
            return enforce(announce(TIP_COMMAND, stopped, "usage", usage, {}))
        case [source, commit]:
            asked = UpstreamRequest(mode="checkout", source=source, ref=commit, pathspecs=())
        case [source, commit, *pathspecs]:
            asked = UpstreamRequest(
                mode="tree", source=source, ref=commit, pathspecs=tuple(pathspecs)
            )
        case other:
            usage = f"{USAGE}  (got {other})"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
            return enforce(announce(CHECKOUT_COMMAND, stopped, "usage", usage, {}))
    command = TIP_COMMAND if asked.mode == "tip" else CHECKOUT_COMMAND
    found = evaluate(asked, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "upstream_refused")
        named = asked.model_dump(mode="json")
        return enforce(announce(command, decision, code, reasons(found), named))
    try:
        if asked.mode == "tip":
            commit = tip(asked.source, asked.ref)
            note = f"{asked.source} {asked.ref} is at {commit}"
            return enforce(announce(command, decision, "tip_resolved", note, {"commit": commit}))
        if asked.mode == "checkout":
            target = str(checkout(asked.source, asked.ref))
            note = f"{asked.source} at {asked.ref} is checked out at {target}"
            return enforce(announce(command, decision, "checked_out", note, {"path": target}))
        paths = list(tree(asked.source, asked.ref, asked.pathspecs))
    except ActionableError as failed:
        detail = {"problem": failed.code, "remediation": failed.remediation}
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
        return enforce(announce(command, stopped, "upstream_refused", failed.message, detail))
    note = f"{len(paths)} path(s) at {asked.ref}"
    return enforce(announce(command, decision, "tree_listed", note, {"paths": paths}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
