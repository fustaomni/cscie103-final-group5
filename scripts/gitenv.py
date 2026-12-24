"""A git environment that cannot be redirected by an inherited GIT_DIR.

NAMED gitenv.py, FLAT, DELIBERATELY.
It was scripts/git/env.py first. A directory named `git` on sys.path shadows the
`git` module GitPython installs, and `env` is generic enough to collide with
anything -- the documented failure mode where a file named like a real module is
imported instead of it. Flat names in one directory cannot do that.

KNOWN DEBT, NAMED RATHER THAN HIDDEN: shared helper code belongs in an installed
src/ package, not in scripts/ reached through pythonpath. The 2026 guidance is
explicit -- prefer the src layout, deprecate PYTHONPATH hacks. This repo already
has that arrangement and already imports through it, so this file uses it rather
than enlarging the problem with a shadowing directory. The migration is a change
of its own, not something to half-do inside a branch about worktrees.

THE PROBLEM, IN GIT'S OWN WORDS
"Environment variables, such as GIT_DIR, GIT_WORK_TREE, etc., are exported so
that Git commands run by the hook can correctly locate the repository. If your
hook needs to invoke Git commands in a foreign repository or in a different
working tree of the same repository, then it should clear these environment
variables so they do not interfere with Git operations at the foreign location."

Those variables OVERRIDE `-C` and `cwd`. Any git call made from inside a hook
therefore operates on the hook's repository regardless of where it was pointed.

WHY THIS REPO IS EXPOSED
tests/test_no_data_in_repo.py runs `git ls-files` with cwd=ROOT, and it runs
under the pre-commit hook. Today the hook's repository and ROOT are the same, so
it works by coincidence. From a linked worktree they differ, and the check that
asserts no data is tracked would read a different index entirely -- passing while
inspecting the wrong repository.

Elsewhere the same inheritance produced a real incident: a test fixture's
`git commit` wrote into the actual repository and the stray commit was pushed.

WHY `git rev-parse --local-env-vars` RATHER THAN A HARDCODED LIST
It is git's own enumeration of the repository-routing variables, so it stays
correct when git adds one. A literal list is a second copy of something git
already owns, and it goes stale silently -- the same argument this repo makes
about ci.yml restating the gate list.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from typing import Literal

# HOW GIT'S OUTPUT IS DECODED (F.261). strict by default, as text=True always decoded; a reader
# of arbitrary file content asks for surrogateescape, so a byte that is not UTF-8 is kept as a
# lone surrogate the caller can name, never a UnicodeDecodeError that stops the whole call.
Decoding = Literal["strict", "surrogateescape"]

# GIT WAITS FOR A HELD REFERENCE LOCK (D.651). Worktrees share one common directory, so a prune in
# one and a fetch in another update the same refs; git retries a ref lock 100 ms and packed-refs
# 1 s by default, then fails with "cannot lock ref". Set as environment pairs AFTER the scrub
# (GIT_CONFIG_COUNT is a routing variable git lists), and a caller's own -c still wins.
LOCK_WAIT = {
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.filesRefLockTimeout",
    "GIT_CONFIG_VALUE_0": "10000",
    "GIT_CONFIG_KEY_1": "core.packedRefsTimeout",
    "GIT_CONFIG_VALUE_1": "10000",
}


def routing_overrides_present() -> dict[str, str]:
    """Which routing variables are set right now, for diagnostics.

    Reads the declared snapshot rather than os.environ directly, so "what does
    this project depend on" has ONE answer instead of one per file. The absence
    of a single answer is what made four CI failures hard to diagnose.
    """
    from environment import snapshot

    return snapshot().git_routing_overrides


def scrubbed_env(
    index: str | os.PathLike[str] | None = None, *, base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """A copy of the environment with git's repository-routing variables removed.

    index NAMES A TEMPORARY INDEX FILE (D.241). It is set AFTER the scrub, because
    GIT_INDEX_FILE is one of the variables the scrub removes: a folder can then be compared
    with a commit while no worktree's real index is read or written.
    """
    # A BASE A CALLER HAS ALREADY CLEANED (D.296, from cs1090a-recsys A.214), as a sibling merge
    # commit cleans away VIRTUAL_ENV, is scrubbed here too, so this module stays the one owner of
    # what a git child process inherits.
    environment = dict(os.environ if base is None else base)

    listing = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode != 0:
        # FAIL CLOSED ON THE FALLBACK. If git cannot enumerate them, remove every
        # GIT_ variable rather than guessing at a subset: over-removing makes git
        # resolve from cwd, which is exactly what the caller asked for.
        environment = {
            key: value for key, value in environment.items() if not key.startswith("GIT_")
        }
    else:
        for name in listing.stdout.split():
            environment.pop(name, None)

    if index is not None:
        environment["GIT_INDEX_FILE"] = os.fspath(index)
    return environment


# A FETCH THAT LOSES THE REF RACE IS RETRIED ONCE (F.120). Worktrees share remote-tracking
# refs, so another worktree's fetch can move one between this fetch's read and its
# compare-and-swap, which git refuses as "is at X but expected Y". A second fetch reads the
# moved ref and applies; any other failure is returned as git gave it.
RACE_SIGNS = ("but expected",)


def lost_ref_race(done: subprocess.CompletedProcess[str]) -> bool:
    """Whether git refused a ref update because another process moved the ref first."""
    return done.returncode != 0 and any(sign in done.stderr for sign in RACE_SIGNS)


def git(
    *args: str,
    cwd: str | os.PathLike[str] | None = None,
    index: str | os.PathLike[str] | None = None,
    extra_env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    errors: Decoding = "strict",
) -> subprocess.CompletedProcess[str]:
    """Run git with a scrubbed environment, resolving the repo from cwd alone.

    index, when given, is a temporary index file for this one call (D.241). stdin, when given,
    is what git reads, as fast-import reads its stream (D.542). errors decodes what git prints;
    surrogateescape keeps a byte that is not UTF-8 instead of raising on it (F.261).
    """
    done = _once(args, cwd, index, extra_env, stdin, errors)
    if args[:1] == ("fetch",) and lost_ref_race(done):
        done = _once(args, cwd, index, extra_env, stdin, errors)
    return done


def _once(
    args: tuple[str, ...],
    cwd: str | os.PathLike[str] | None,
    index: str | os.PathLike[str] | None,
    extra_env: Mapping[str, str] | None,
    stdin: str | None,
    errors: Decoding,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        input=stdin,
        capture_output=True,
        text=True,
        errors=errors,  # F.261: what the caller asked; strict unless it said otherwise
        check=False,
        cwd=cwd,
        # SET AFTER THE SCRUB, AS index IS (D.488): what one call adds, never routing.
        env={**scrubbed_env(index), **LOCK_WAIT, **(extra_env or {})},
    )
