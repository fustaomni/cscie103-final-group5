# scripts/commit.py
"""Committing, as a task that decides before it acts.

WHAT THIS FIXES. Every commit in this repository was made by hand as
`git commit --file /tmp/commit-msg.txt --no-verify`. Two defects in one habit:

    NOT A TASK      mise.toml states that every project operation is a task,
                    "not a remembered command, not a paste from scrollback".
                    The most frequent operation here was the exception.

    --no-verify     the pre-commit hooks -- start:check, fmt, lint -- were
                    skipped on EVERY commit. The gate was only reached at push
                    time, so a protected-branch commit or an unformatted file
                    was caught late or not at all.

THIS MODULE DECIDES, THEN ACTS.

plan_commit answers one question -- may this commit proceed, and with what --
and returns the answer as a command-outcome/v1 envelope without touching git, so
the decision is testable without a repository and a caller can show what WOULD
happen before anything is staged. execute_commit consults that plan first and,
only when it allows the commit, stages the named paths and commits them through
the hooks; a refusal from the plan is returned untouched and git is never run.

NAMED PATHS, NEVER -A. `git add -A` swept a stray zero-byte file into a commit
earlier in this project; scripts/check_repo_hygiene.py exists because of it.
Naming the paths makes the content of a commit a decision rather than whatever
the working tree happened to hold.

THE ORDER OF REFUSALS IS DELIBERATE. The branch is checked first because it is
the cheapest and most fundamental guard. The subject is checked BEFORE the
paths, so a rejected message never leaves a half-staged index behind.

ONLY THE NAMED PATHS ARE COMMITTED (D.343). A path someone else staged -- an IDE, a stray
`git add` -- is refused by name once the plan allows the commit, and commit:unstage is the way
out: it unstages named, staged paths with `git restore --staged`, never reset, so no file on
disk changes. The index is committed as it stands, never through a pathspec (F.150): a pathspec
makes git build the commit in a temporary index, so a pre-commit hook's `git add` (lefthook's
stage_fixed) reached the commit but not the real index, which was left behind HEAD. The second
protection is a re-read of the index once the named paths are staged, refused by name like the
first; a held merge (D.360) is committed the same way. A commit whose index still differs from it
at a named path is a failure, never reported as committed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from command_outcome import CommandOutcome
from gitenv import git as scrubbed_git

__all__ = [
    "CONVENTIONAL_SUBJECT",
    "PROTECTED",
    "execute_commit",
    "execute_unstage",
    "main",
    "plan_commit",
    "run_git",
]

ROOT = Path(__file__).resolve().parent.parent

# GITFLOW: work happens on a feature branch cut from origin/develop. The same
# set start:check guards, restated here because --no-verify meant that guard
# never ran on a commit.
PROTECTED = frozenset({"develop", "main"})

# CONVENTIONAL COMMITS, ANCHORED AT BOTH ENDS.
#
# An unanchored pattern accepts prose that merely CONTAINS a type -- "this is
# not a feat(x): subject" would match in the middle and pass. The ^ and the
# explicit alternation are what make this a format check rather than a search.
#
# The scope is optional because "fix: ..." is valid; the ! is optional because a
# breaking change marks itself.
CONVENTIONAL_SUBJECT = re.compile(
    r"^(?:feat|fix|refactor|test|docs|chore|ci|build|perf|style|revert)"
    r"(?:\([a-z0-9][a-z0-9:_-]*\))?!?: .+$"
)


def _outcome(
    code: str, message: str, verdict: str, command: str = "commit", **data: object
) -> CommandOutcome:
    """One envelope, so every exit from this module has the same shape."""
    return CommandOutcome.model_validate(
        {
            "command": command,
            "outcome": verdict,
            "code": code,
            "message": message,
            "data": data,
        }
    )


def plan_commit(
    branch: str,
    message: str,
    paths: Sequence[str],
    root: Path = ROOT,
    tracked: frozenset[str] = frozenset(),
) -> CommandOutcome:
    """Decide whether this commit may proceed, and say why when it may not.

    REFUSED, NOT FAILED. Every negative answer here is the command working
    correctly and declining: the branch is protected, the subject is not
    conventional, no path was named. None of them is a crash, and the exit code
    says so -- 2 rather than 1 -- so a caller can tell a rule from a bug.
    """
    if branch in PROTECTED:
        return _outcome(
            "protected_branch",
            f"refusing to commit on {branch!r}: work happens on a feature branch "
            "cut from origin/develop",
            "refused",
            branch=branch,
        )

    # THE FIRST LINE IS THE SUBJECT. A body may say anything; the subject is the
    # part every tool, changelog and reader depends on.
    subject = message.split("\n", 1)[0]
    if CONVENTIONAL_SUBJECT.match(subject) is None:
        return _outcome(
            "unconventional_subject",
            f"the subject {subject!r} is not a conventional commit: "
            "expected type(scope): description",
            "refused",
            subject=subject,
        )

    if not paths:
        return _outcome(
            "no_paths_named",
            "no paths named: committing nothing and reporting success is not an outcome",
            "refused",
        )

    # A MISTYPED PATH WOULD OTHERWISE STAGE NOTHING AND COMMIT NOTHING, while
    # the command reported success -- the claim-without-effect shape this
    # repository keeps removing.
    # A TRACKED PATH ABSENT FROM DISK IS A DELETION, not a typo: `git add` records its
    # removal (since git 2.0), so only a path neither on disk nor tracked is refused (D.79).
    missing = [name for name in paths if not (root / name).exists() and name not in tracked]
    if missing:
        return _outcome(
            "path_not_found",
            f"named but not on disk: {', '.join(sorted(missing))}",
            "refused",
            missing=sorted(missing),
        )

    return _outcome(
        "ready_to_commit",
        f"{len(paths)} path(s) ready on {branch}",
        "success",
        branch=branch,
        subject=subject,
        # A LIST, NOT A TUPLE: JsonValue admits lists, and a tuple would fail at
        # the contract boundary rather than silently serialising.
        paths=list(paths),
    )


GitRunner = Callable[[list[str]], tuple[int, str]]
NEWLINE = chr(10)
# A LEFTHOOK SUMMARY LINE (D.124): a check or a glove, the job's name, then its time.
HOOK_JOB = re.compile(
    r"^(?P<mark>\u2714\ufe0f?|\U0001f94a)\s+"
    r"(?P<job>.+?) \(\d+(?:\.\d+)? seconds\)$"
)


def hook_jobs(output: str) -> tuple[list[str], list[str]]:
    """The hook jobs a commit's output names: those that passed, then those that refused it."""
    passed: list[str] = []
    refused: list[str] = []
    for line in output.splitlines():
        found = HOOK_JOB.match(line.strip())
        if found is not None:
            judged = passed if found["mark"].startswith("\u2714") else refused
            judged.append(found["job"])
    return passed, refused


def run_git(argv: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    """The real boundary: run git; report its code, and stdout on success or stderr on failure.

    STDOUT ON SUCCESS: what git answered, for a caller that reads it. On failure the text is
    stderr, what git said went wrong.
    """
    done = scrubbed_git(*argv, cwd=cwd)
    if done.returncode != 0:
        return done.returncode, done.stderr.strip()
    # A COMMIT'S HOOKS SPEAK ON STDERR (D.124): git gives a hook's output to its own stderr,
    # so a commit answers with both streams; every other call answers on stdout alone.
    said = done.stdout + done.stderr if "commit" in argv else done.stdout
    return done.returncode, said.strip()


UNSTAGE = "commit:unstage"


def _staged(git: GitRunner) -> tuple[frozenset[str], str | None]:
    """The staged paths, NUL-separated so any name survives; git's error when it cannot say."""
    code, listed = git(["diff", "--cached", "--name-only", "-z"])
    if code != 0:
        return frozenset(), listed
    return frozenset(name for name in listed.split("\0") if name), None


def _covered(entry: str, paths: Sequence[str]) -> bool:
    """Is entry a named path, or inside a named directory? By parts: a/bc is not under a/b."""
    target = PurePosixPath(entry).parts
    for name in paths:
        named = PurePosixPath(name).parts
        if target[: len(named)] == named:
            return True
    return False


def refuse_unnamed(
    paths: Sequence[str], staged: frozenset[str], held: bool = False
) -> CommandOutcome | None:
    """A staged path the commit was not given, refused by name with its remedy (D.343, D.371).

    A HELD MERGE IS COMMITTED WHOLE (D.360), so a path its merge staged is part of the merge:
    unstaging it would drop the merged side's change from the merge commit. The refusal stays,
    so a commit's contents are still a decision, but its remedy is to name the path too, and
    held and remedy are data, so a caller branches on them rather than on the message (D.371).
    """
    unnamed = sorted(entry for entry in staged if not _covered(entry, paths))
    if not unnamed:
        return None
    listed = ", ".join(unnamed)
    if held:
        message = (
            f"staged but not named, in a held merge: {listed}; name them too, since a merge "
            "is committed whole and unstaging them would drop them from it"
        )
        remedy = "name"
    else:
        message = f"staged but not named: {listed}; unstage them with commit:unstage"
        remedy = "unstage"
    return _outcome("staged_unnamed", message, "refused", unnamed=unnamed, held=held, remedy=remedy)


def _merge_held(git: GitRunner) -> bool:
    """Whether a merge is held: git names MERGE_HEAD's commit only while one is (D.360)."""
    code, named = git(["rev-parse", "-q", "--verify", "MERGE_HEAD"])
    return code == 0 and bool(named)


def execute_unstage(paths: Sequence[str], git: GitRunner = run_git) -> CommandOutcome:
    """commit:unstage -- named, staged paths leave the index, their files untouched (D.343).

    `git restore --staged`, NEVER reset: reset's other modes discard work, and restore --staged
    has no such neighbour. A named path that is not staged is refused by name: reporting it as
    unstaged would be a claim without effect.
    """
    if not paths:
        message = "no paths named: name the paths to unstage"
        return _outcome("no_paths_named", message, "refused", command=UNSTAGE)
    staged, unreadable = _staged(git)
    if unreadable is not None:
        message = "could not read the index: " + unreadable
        return _outcome("index_unreadable", message, "failed", command=UNSTAGE)
    idle = sorted(name for name in paths if not any(_covered(entry, [name]) for entry in staged))
    if idle:
        message = f"named but not staged: {', '.join(idle)}"
        return _outcome("not_staged", message, "refused", command=UNSTAGE, idle=idle)
    code, err = git(["restore", "--staged", "--", *paths])
    if code != 0:
        return _outcome("unstage_failed", "git refused: " + err, "failed", command=UNSTAGE)
    message = f"unstaged {len(paths)} path(s); their files are untouched"
    return _outcome("unstaged", message, "success", command=UNSTAGE, paths=list(paths))


def _known(git: GitRunner, name: str) -> bool:
    """Tracked: in the index, or in HEAD with its deletion already staged (D.79, F.188).

    A DELETION source:apply STAGED IS OUT OF THE INDEX, so ls-files alone called it a typo. HEAD
    still holds it, and git commits its removal; a path neither holds is still refused.
    """
    if git(["ls-files", "--error-unmatch", "--", name])[0] == 0:
        return True
    code, staged = git(["diff", "--cached", "--name-only", "--diff-filter=D", "-z", "--", name])
    return code == 0 and name in staged.split("\0")


def execute_commit(
    branch: str,
    message: str,
    paths: Sequence[str],
    git: GitRunner = run_git,
    root: Path = ROOT,
) -> CommandOutcome:
    """Stage the named paths and commit them, THROUGH THE HOOKS.

    NO --no-verify, which is why this task exists: every commit here carried it,
    so start:check, fmt and lint never ran on a commit.

    THE PLAN IS CONSULTED FIRST and its refusal returned untouched, so git is
    never reached when a rule says no.

    THE MESSAGE GOES THROUGH A FILE: -m is where shell quoting breaks.

    A NEW COMMIT, NEVER AN AMEND (D.299): an amend replaces the commit HEAD names, which other
    worktrees, CI runs and plan trailers already hold. A wrong commit is corrected by the next.
    """
    # OBSERVED, NOT ASSUMED: git's own index says which absent paths are tracked deletions.
    absent = [name for name in paths if not (root / name).exists()]
    tracked = frozenset(name for name in absent if _known(git, name))
    planned = plan_commit(
        branch=branch,
        message=message,
        paths=paths,
        root=root,
        tracked=tracked,
    )
    if planned.outcome != "success":
        return planned

    # THE INDEX IS READ ONLY ONCE THE RULES ALLOW A COMMIT (D.343): a refused plan never
    # reaches git, and a path someone else staged is refused before anything is staged.
    staged, unreadable = _staged(git)
    if unreadable is not None:
        return _outcome("index_unreadable", "could not read the index: " + unreadable, "failed")
    # A HELD MERGE IS KNOWN BEFORE THE REFUSAL (D.371): its remedy depends on it, and the
    # same observation decides below whether the index is committed whole.
    held = _merge_held(git)
    refused = refuse_unnamed(paths, staged, held)
    if refused is not None:
        return refused

    # A PATH GONE FROM DISK IS STAGED AS A REMOVAL (F.188): `git add` of one already out of the
    # index is an unmatched pathspec, and rm --cached --ignore-unmatch takes it either way.
    present = [name for name in paths if (root / name).exists()]
    gone = [name for name in paths if not (root / name).exists()]
    code, err = git(["add", "--", *present]) if present else (0, "")
    if code == 0 and gone:
        code, err = git(["rm", "--cached", "--ignore-unmatch", "--quiet", "--", *gone])
    if code != 0:
        return _outcome("stage_failed", "could not stage: " + err, "failed", paths=list(paths))

    # NOTHING STAGED IS FOUND BEFORE GIT IS ASKED (D.508): diff --cached --quiet exits 0 when
    # the index matches HEAD and 1 when it differs. A held merge is exempt: git commits a merge
    # whose tree equals HEAD's, because the commit still records the merged parent.
    if not held:
        differs, unread = git(["diff", "--cached", "--quiet"])
        if differs == 0:
            return _outcome(
                "nothing_to_commit",
                "nothing to commit: every named path is already recorded on " + branch,
                "success",
                branch=branch,
                paths=list(paths),
            )
        if differs != 1:
            return _outcome("index_unreadable", "could not read the index: " + unread, "failed")

    # THE INDEX IS COMMITTED AS IT STANDS, NEVER THROUGH A PATHSPEC (F.150). A pathspec makes git
    # build the commit in a temporary index, so a pre-commit hook's `git add` (lefthook's
    # stage_fixed) reached the commit and not the real index, left behind HEAD; git refuses a
    # pathspec mid-merge anyway (D.360). The second protection the pathspec gave is this re-read:
    # once the named paths are staged, a path someone else staged meanwhile is refused by name.
    late, unreadable = _staged(git)
    if unreadable is not None:
        return _outcome("index_unreadable", "could not read the index: " + unreadable, "failed")
    strays = sorted(entry for entry in late if not _covered(entry, paths))
    if strays:
        listed = ", ".join(strays)
        message = f"staged but not named, after staging: {listed}; nothing was committed"
        return _outcome("staged_unnamed_late", message, "refused", unnamed=strays, held=held)

    # delete_on_close=False IS THE DOCUMENTED ANSWER TO EXACTLY THIS NEED.
    #
    # git must reopen the file by name, so it cannot be deleted at close; it
    # must still be deleted afterwards, because a message file left behind is a
    # draft someone later mistakes for the current one.
    #
    # Two earlier shapes were worse. delete=False with os.unlink in a finally
    # met the second obligation and not the first: ruff's SIM115 saw that the
    # HANDLE escaped the context manager, so a raising write would leak it.
    #
    # CPython names this case: "to use the file name within a with statement,
    # set the delete_on_close parameter to be false. The latter approach is
    # recommended as it provides assistance in automatic cleaning of the
    # temporary file upon the context manager exit." The removal becomes the
    # context manager's obligation rather than mine, so no exit path skips it.
    # THE COMMIT AS DATA (D.124): the parent it is made on, read before git commits.
    found, parent = git(["rev-parse", "HEAD"])
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete_on_close=False, encoding="utf-8"
    ) as draft:
        draft.write(message if message.endswith(NEWLINE) else message + NEWLINE)
        # CLOSED SO GIT SEES THE WHOLE MESSAGE: an unflushed buffer would hand
        # git a truncated file, and a short commit message is worse than none.
        draft.close()
        code, err = git(["commit", "--file", draft.name])

    if code != 0:
        return _outcome(
            "commit_failed",
            "git refused: " + err,
            "failed",
            branch=branch,
            refused_by=[*hook_jobs(err)[1]],
        )

    _, sha = git(["rev-parse", "HEAD"])
    # THE INDEX MATCHES THE COMMIT, OR IT IS NOT REPORTED AS DONE (F.150): an index left behind
    # HEAD reads as a modified worktree, which worktree:refresh and worktree:remove then refuse.
    code, left = git(["diff", "--cached", "--name-only", "-z", "HEAD", "--", *paths])
    stale = sorted(name for name in left.split("\0") if name) if code == 0 else [left]
    if stale:
        message = f"committed {sha}, but the index differs from it at: {', '.join(stale)}"
        return _outcome("index_stale", message, "failed", branch=branch, sha=sha, stale=stale)
    subject = message.split(NEWLINE, 1)[0]
    return _outcome(
        "committed",
        "committed " + str(len(paths)) + " path(s) on " + branch,
        "success",
        branch=branch,
        subject=subject,
        paths=list(paths),
        sha=sha,
        hooks=[*hook_jobs(err)[0]],
        parent=parent if found == 0 else None,
    )


def current_branch(git: GitRunner = run_git) -> str:
    """The branch this shell is on, read once at the boundary.

    PASSED IN, NOT READ INSIDE main(). The branch is ambient state; reading it
    where the decision happens would make the decision untestable without
    checking out a protected branch to prove the guard fires.
    """
    code, _ = git(["rev-parse", "--abbrev-ref", "HEAD"])
    if code != 0:
        return "(unknown)"
    done = scrubbed_git("rev-parse", "--abbrev-ref", "HEAD", cwd=ROOT)
    return done.stdout.strip() or "(unknown)"


def main(
    argv: Sequence[str] | None = None,
    branch: str | None = None,
    git: GitRunner = run_git,
) -> int:
    """Commit the named paths, and report the outcome as data.

    STDOUT CARRIES THE ENVELOPE AND NOTHING ELSE, which is what
    command-outcome/v1 says it is for. A caller pipes this into jq; progress and
    diagnostics belong on stderr.

    THE EXIT CODE IS THE ENVELOPE'S -- 0, 1 or 2 -- so a shell branches on a
    refusal without parsing a word.

    --path REPEATS rather than splitting a list, so a path containing a space
    needs no quoting convention invented for it.
    """
    given = list(sys.argv[1:] if argv is None else argv)
    if given[:1] == ["unstage"]:
        unstage = argparse.ArgumentParser(prog=UNSTAGE, add_help=True)
        unstage.add_argument("--path", "-p", action="append", default=[])
        named = unstage.parse_args(given[1:])
        unstaged = execute_unstage(tuple(named.path), git=git)
        print(json.dumps(unstaged.model_dump(), indent=2))
        return unstaged.exit_code
    parser = argparse.ArgumentParser(prog="commit", add_help=True)
    parser.add_argument("--message", "-m", required=True)
    parser.add_argument("--path", "-p", action="append", default=[])
    parsed = parser.parse_args(given)

    outcome = execute_commit(
        branch=branch if branch is not None else current_branch(git),
        message=parsed.message,
        paths=tuple(parsed.path),
        git=git,
    )
    print(json.dumps(outcome.model_dump(), indent=2))
    return outcome.exit_code


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
