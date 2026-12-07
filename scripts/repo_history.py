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
    if len(args) > 1:
        return _usage(
            "revision", "usage: mise run run repo:history [revision] [--limit N] [--grep P]"
        )
    revision = args[0] if args else "HEAD"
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
