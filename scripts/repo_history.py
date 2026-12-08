# scripts/repo_history.py
"""Commit history, read by a task, as data (D.29).

GROUNDED. git's %(trailers) takes separator and key_value_separator, which "make it
trivial to produce machine-readable (\0-delimited) output". Fields here are NUL-
separated, each record opened by \x1e; trailers are separated by \x1f and a key from
its value by \x1d, so a colon in a value cannot split it. A commit's files come from
`git show --name-only -z`, so no path can break the parse. The audit counted 20 hand
reads of git log and git show.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import NonNegativeInt, PositiveInt

from command_outcome import CommandOutcome
from contract_base import Contract
from gitenv import git

ROOT = Path(__file__).resolve().parent.parent
RECORD, TRAILER, KEY_VALUE = "\x1e", "\x1f", "\x1d"
FORMAT = (
    "--format=%x1e%H%x00%s%x00%aI%x00"
    "%(trailers:only,unfold,separator=%x1f,key_value_separator=%x1d)"
)


class Trailer(Contract):
    key: str
    value: str


class Commit(Contract):
    sha: str
    subject: str
    authored_at: str
    trailers: tuple[Trailer, ...]
    files: tuple[str, ...]


class RepoHistory(Contract):
    """repo-history/v2: commits, newest first, pinned, cut short or paged (D.268)."""

    CONTRACT_ID: ClassVar[str] = "repo-history/v2"

    # v2 ADDS REQUIRED FIELDS (resolved, truncated, next): a major bump, never v1 reshaped.
    contract: Literal["repo-history/v2"] = "repo-history/v2"
    revision: str
    limit: PositiveInt
    commits: tuple[Commit, ...]
    count: NonNegativeInt
    # PINNED AND PAGED (D.268): the commit read, whether the limit cut it short, and where on.
    resolved: str
    truncated: bool
    next: str | None


class Carried(Contract):
    """repo-carried/v1: the merge that carried a commit onto a branch's own line (F.183)."""

    contract: Literal["repo-carried/v1"] = "repo-carried/v1"
    commit: str
    branch: str
    merge: str | None
    subject: str | None


def _files(root: Path, sha: str) -> tuple[str, ...]:
    # FIRST PARENT: git shows no files for a merge by default; against its first parent
    # they are what the merge brought into the branch. A single-parent commit is unchanged.
    shown = git(
        "show",
        "--name-only",
        "-z",
        "--format=",
        "--diff-merges=first-parent",
        "--end-of-options",
        sha,
        cwd=root,
    )
    if shown.returncode != 0:
        # A LISTING GIT REFUSED IS NO EMPTY LISTING (D.268).
        raise ValueError(shown.stderr.strip() or f"git show exited {shown.returncode}")
    return tuple(path.strip("\n") for path in shown.stdout.split("\0") if path.strip("\n"))


def history(root: Path, revision: str, limit: int, grep: str | None = None) -> RepoHistory:
    """The newest `limit` commits reachable from `revision`."""
    grepped = (f"--grep={grep}",) if grep else ()
    # A REVISION IS NEVER AN OPTION (D.267): git keeps parsing options past positional
    # arguments, so --output=<path> would open and truncate that path. Refused as data first.
    if revision.startswith("-"):
        raise ValueError(f"{revision} is option-shaped: a revision never starts with a dash")
    found = git(
        "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}", cwd=root
    )
    if found.returncode != 0:
        raise ValueError(f"{revision} names no commit")
    pinned = found.stdout.strip()
    # ONE MORE THAN ASKED (D.268): its presence is git's own answer that the read was cut short.
    logged = git(
        "log", f"-n{limit + 1}", *grepped, FORMAT, "--end-of-options", pinned, "--", cwd=root
    )
    if logged.returncode != 0:
        raise ValueError(logged.stderr.strip() or f"git log exited {logged.returncode}")
    records = logged.stdout.split(RECORD)[1:]
    truncated = len(records) > limit
    following = records[limit].split("\0", 1)[0] if truncated else None
    commits = []
    for record in records[:limit]:
        fields = record.rstrip("\n").split("\0", 3)
        if len(fields) != 4:
            raise ValueError(f"malformed git log record: {record!r}")
        sha, subject, authored_at, raw = fields
        trailers = tuple(
            Trailer(key=key, value=value)
            for key, _, value in (item.partition(KEY_VALUE) for item in raw.split(TRAILER) if item)
        )
        commits.append(
            Commit(
                sha=sha,
                subject=subject,
                authored_at=authored_at,
                trailers=trailers,
                files=_files(root, sha),
            )
        )
    return RepoHistory(
        revision=revision,
        limit=limit,
        commits=tuple(commits),
        count=len(commits),
        resolved=pinned,
        truncated=truncated,
        next=following,
    )


def _resolved(root: Path, revision: str) -> str:
    """The commit a revision names; an option-shaped or unknown revision is refused (D.267)."""
    if revision.startswith("-"):
        raise ValueError(f"{revision} is option-shaped: a revision never starts with a dash")
    found = git(
        "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}", cwd=root
    )
    if found.returncode != 0:
        raise ValueError(f"{revision} names no commit")
    return found.stdout.strip()


def _listed(root: Path, *args: str) -> tuple[str, ...]:
    """git rev-list's commits; a listing git refused is no empty listing (D.268)."""
    listed = git("rev-list", *args, cwd=root)
    if listed.returncode != 0:
        raise ValueError(listed.stderr.strip() or f"git rev-list exited {listed.returncode}")
    return tuple(listed.stdout.split())


def carried(root: Path, commit: str, branch: str) -> Carried:
    """The merge that brought `commit` onto `branch`'s first-parent line, or None (F.183).

    GROUNDED (git when-merged): the oldest commit on the branch's first-parent history that
    holds the commit. The merges on the ancestry path from the commit are walked oldest first,
    kept to the branch's own line, and the carrier is the first whose first parent does not
    already hold the commit; a commit made on the line itself was carried by no merge.
    """
    sha, tip = _resolved(root, commit), _resolved(root, branch)
    if git("merge-base", "--is-ancestor", sha, tip, cwd=root).returncode != 0:
        raise ValueError(f"{commit} is not in {branch}")
    span = f"{sha}..{tip}"
    # TOPOLOGICAL, NOT BY DATE: git log orders by commit time, so commits made in the same
    # second come back in any order; oldest-first must mean parents before children.
    merges = _listed(root, "--topo-order", "--ancestry-path", "--merges", "--reverse", span)
    line = set(_listed(root, "--first-parent", span))
    for merge in merges:
        held = git("merge-base", "--is-ancestor", sha, f"{merge}^1", cwd=root)
        if held.returncode not in (0, 1):
            raise ValueError(held.stderr.strip() or f"git merge-base exited {held.returncode}")
        if merge in line and held.returncode != 0:
            shown = git("log", "-1", "--format=%s", merge, cwd=root)
            return Carried(commit=sha, branch=branch, merge=merge, subject=shown.stdout.strip())
    return Carried(commit=sha, branch=branch, merge=None, subject=None)


def _carried(commit: str, branch: str) -> int:
    """repo:history --carried <commit> [branch], as command-outcome/v1 data (F.183)."""
    try:
        found = carried(ROOT, commit, branch)
    except ValueError as problem:
        envelope = CommandOutcome.model_validate(
            {
                "command": "repo:history",
                "outcome": "refused",
                "code": "carrier_refused",
                "message": str(problem),
                "data": {"commit": commit, "branch": branch},
            }
        )
    else:
        carrier = found.merge or "no merge: it was committed on the branch's own line"
        envelope = CommandOutcome.model_validate(
            {
                "command": "repo:history",
                "outcome": "success",
                "code": "carrier_read",
                "message": f"{commit} reached {branch} by {carrier}",
                "data": found.model_dump(mode="json"),
            }
        )
    print(json.dumps(envelope.model_dump(), indent=2))
    return envelope.exit_code


def _usage(argument: str, message: str) -> int:
    """A malformed invocation, refused as command-outcome/v1 data, never as prose (D.145)."""
    envelope = CommandOutcome.model_validate(
        {
            "command": "repo:history",
            "outcome": "refused",
            "code": "usage_invalid",
            "message": message,
            "data": {"argument": argument},
        }
    )
    print(json.dumps(envelope.model_dump(), indent=2))
    return envelope.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    """repo:history [revision] [--limit N]."""
    args = list(sys.argv[1:] if argv is None else argv)
    limit = 20
    if "--limit" in args:
        at = args.index("--limit")
        if at + 1 >= len(args) or not args[at + 1].isdigit() or int(args[at + 1]) < 1:
            return _usage("--limit", "--limit needs a positive number")
        limit = int(args[at + 1])
        del args[at : at + 2]
    grep = None
    if "--grep" in args:
        at = args.index("--grep")
        if at + 1 >= len(args) or not args[at + 1]:
            return _usage("--grep", "--grep needs a pattern")
        grep = args[at + 1]
        del args[at : at + 2]
    carry: str | None = None
    if "--carried" in args:
        at = args.index("--carried")
        if at + 1 >= len(args) or not args[at + 1]:
            return _usage("--carried", "--carried needs a commit")
        carry = args[at + 1]
        del args[at : at + 2]
    if len(args) > 1:
        return _usage(
            "revision", "usage: mise run run repo:history [revision] [--limit N] [--grep P]"
        )
    revision = args[0] if args else "HEAD"
    if carry is not None:
        return _carried(carry, revision)
    try:
        read = history(ROOT, revision, limit, grep)
    except ValueError as problem:
        envelope = CommandOutcome.model_validate(
            {
                "command": "repo:history",
                "outcome": "refused",
                "code": "history_refused",
                "message": str(problem),
                "data": {"revision": revision},
            }
        )
    else:
        envelope = CommandOutcome.model_validate(
            {
                "command": "repo:history",
                "outcome": "success",
                "code": "history_read",
                "message": f"{read.count} commit(s) from {revision}",
                "data": read.model_dump(mode="json"),
            }
        )
    print(json.dumps(envelope.model_dump(), indent=2))
    return envelope.exit_code


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
