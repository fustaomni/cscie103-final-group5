# scripts/sync.py
"""Return to develop, bring every long-lived branch current, and remove only what is safe.

WHY THIS IS A SCRIPT AND NOT A SHELL PIPELINE
The previous implementation deleted every branch whose upstream reported [gone].
When a worktree held one, git refused and the task aborted mid-sync. The fix is
not a filter -- it is having a model of the state, so "may this be deleted" is
answered by the state rather than discovered from an error.

EVERY LONG-LIVED BRANCH, NOT ONLY THE ONE CHECKED OUT (D.10). sync pulled the
branch it stood on and nothing else, so local main sat eleven releases behind.
A branch nobody has checked out is updated with `git fetch origin main:main`,
which git refuses unless it is a fast-forward -- a divergence surfaces instead
of being clobbered. git also refuses to fetch into a branch a worktree holds, so
that one is fast-forwarded inside its own worktree, and only when it is clean.
Ahead and diverged need a person: they are reported, never forced.

THEN THE INVARIANT IS ASKED, NOT ASSUMED. machine.branches judges the state
after the updates, and anything still out of place fails sync loudly.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

import machine_trust
from contract_base import Contract
from env_sync import environment_denials, follow_lock
from gitenv import git
from opa import denials
from repo_state import INTEGRATION_BRANCH, PROTECTED_BRANCHES, RepositoryState, gather

ROOT = Path(__file__).resolve().parent.parent

Action = Literal["fast_forward", "fast_forward_in_worktree", "held_dirty", "diverged", "ahead"]

REPORTS: dict[str, str] = {
    "held_dirty": "behind its remote, but checked out with uncommitted changes; "
    "commit or stash them there, then sync again",
    "diverged": "diverged from its remote; resolve it by hand -- sync never forces",
    "ahead": "holds commits its remote lacks; long-lived branches change only by pull request",
}


class Update(Contract):
    """What sync does, or reports, for one long-lived branch out of place."""

    branch: str
    action: Action
    # The git arguments to run; None when the branch is reported, not touched.
    argv: tuple[str, ...] | None = None


def updates(state: RepositoryState) -> tuple[Update, ...]:
    """The remediation for every long-lived branch not in sync with its remote."""
    dirty = {worktree.path: worktree.is_dirty for worktree in state.worktrees}
    planned: list[Update] = []
    for branch in state.branches:
        name = branch.name
        if name not in PROTECTED_BRANCHES:
            continue
        if branch.position in ("diverged", "ahead"):
            planned.append(Update(branch=name, action=branch.position))
        elif branch.position == "behind":
            # NARROWED ONCE: who holds the branch decides how it catches up.
            holder = branch.held_by
            if holder is None:
                fetch = ("fetch", "origin", f"{name}:{name}")
                planned.append(Update(branch=name, action="fast_forward", argv=fetch))
            elif dirty.get(holder, True):
                # An unknown worktree is treated as dirty: never touch what is not seen.
                planned.append(Update(branch=name, action="held_dirty"))
            else:
                merge = ("-C", str(holder), "merge", "--ff-only", f"origin/{name}")
                planned.append(Update(branch=name, action="fast_forward_in_worktree", argv=merge))
    return tuple(planned)


def run(*args: str, cwd: Path = ROOT) -> None:
    result = git(*args, cwd=cwd)
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        raise SystemExit(f"git {' '.join(args)} failed")
    if result.stdout.strip():
        print(result.stdout.strip())


# EXPLICIT, NOT CONFIGURED (F.133). `git pull` merges whatever the branch's tracking
# configuration names, so a checkout whose develop has no upstream, or names a ref the fetch
# did not bring in, failed sync with "no such ref was fetched". sync names both halves: the
# remote branch it fetches and the remote-tracking ref it fast-forwards to. --ff-only keeps
# the rule that sync never forces: a diverged develop is refused, as before.
CATCH_UP: tuple[tuple[str, ...], ...] = (
    (
        "fetch",
        "origin",
        f"+refs/heads/{INTEGRATION_BRANCH}:refs/remotes/origin/{INTEGRATION_BRANCH}",
    ),
    ("merge", "--ff-only", f"origin/{INTEGRATION_BRANCH}"),
)


def catch_up(repo: Path) -> None:
    """Fast-forward repo's develop to the remote's, whatever its tracking says (F.133)."""
    for argv in CATCH_UP:
        run(*argv, cwd=repo)


def develop_holder(root: Path) -> Path | None:
    """The worktree that has develop checked out, as git lists it, or None (F.170)."""
    listed = git("worktree", "list", "--porcelain", cwd=root)
    if listed.returncode != 0:
        print(listed.stderr.strip(), file=sys.stderr)
        raise SystemExit("git worktree list --porcelain failed")
    path: Path | None = None
    for line in listed.stdout.splitlines():
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{INTEGRATION_BRANCH}" and path is not None:
            return path
    return None


def prepare(root: Path) -> Path:
    """Where develop is caught up: the worktree that holds it, else root switched to it (F.170).

    A BRANCH LIVES IN ONE WORKTREE. git refuses to switch to develop while another worktree
    holds it, so sync run from a feature worktree failed and caught nothing up. When a worktree
    holds develop, it is caught up there and this worktree's branch is left alone; only when
    none does is root switched, and never with a dirty tree.
    """
    holder = develop_holder(root)
    if holder is not None:
        return holder
    current = git("rev-parse", "--abbrev-ref", "HEAD", cwd=root).stdout.strip()
    if current != INTEGRATION_BRANCH:
        # REFUSE TO SWITCH WITH A DIRTY TREE. `git switch` carries uncommitted
        # changes across, which silently moved work off a feature branch onto
        # develop -- where the pre-commit guard then refuses to commit it.
        status = git("status", "--porcelain", cwd=root)
        if status.stdout.strip():
            raise SystemExit(
                f"refusing: on {current} with uncommitted changes.\n"
                "sync switches to develop, which would carry them off this "
                "branch. Commit or stash them first."
            )
        run("switch", INTEGRATION_BRANCH, cwd=root)
    return root


def _trust(path: Path) -> machine_trust.TrustDecision:
    """The one trust (D.293): this checkout's mise.toml, gated, then trusted by its own path."""
    return machine_trust.trust(path, (path / "mise.toml").read_text(encoding="utf-8"))


def retrust_if_rewritten(repo: Path, before: str) -> None:
    """A pull that rewrote mise.toml re-trusts it, or fails the sync (D.293, recsys A.126)."""
    diff = git(
        "diff",
        "--quiet",
        "--end-of-options",
        before,
        "HEAD",
        "--",
        "mise.toml",
        cwd=repo,
    )
    if diff.returncode == 0:
        return
    decision = _trust(repo)
    if not decision.trusted:
        raise SystemExit(
            f"synced {repo}, but its changed mise.toml is not trusted: "
            f"run mise run run machine:trust {repo}"
        )


def main() -> int:
    where = prepare(ROOT)
    before = git("rev-parse", "HEAD", cwd=where).stdout.strip()
    catch_up(where)
    run("remote", "prune", "origin")

    # THE ENVIRONMENT FOLLOWS THE LOCK (D.38): a pull that changed uv.lock installs it.
    environment = follow_lock(where, before)
    retrust_if_rewritten(where, before)

    state = gather(ROOT)

    for update in updates(state):
        if update.argv is not None:
            run(*update.argv)
            print(f"current {update.branch}: fast-forwarded to its remote")
        else:
            print(f"kept    {update.branch}: {REPORTS[update.action]}")

    for branch in state.deletable:
        # -d, not -D. It refuses anything not fully merged, so it stays a check
        # rather than an instruction -- the model has already established that
        # this branch IS merged, and the two agreeing is the point.
        result = git("branch", "-d", branch.name, cwd=ROOT)
        if result.returncode != 0:
            print(f"could not delete {branch.name}: {result.stderr.strip()}", file=sys.stderr)
        else:
            print(f"deleted {branch.name}")

    # REPORTED, NOT SKIPPED. A cleanup that quietly leaves something behind is
    # the failure this rewrite exists to remove.
    for branch in state.blocked:
        print(f"kept    {branch.name}: {branch.blocked_because}")

    if not state.deletable and not state.blocked:
        print("no branches to clean up")

    after = gather(ROOT)
    print()
    for worktree in after.worktrees:
        marker = "main" if worktree.is_main else "linked"
        dirty = " [dirty]" if worktree.is_dirty else ""
        print(f"{marker:7} {worktree.path}  {worktree.branch or '(detached)'}{dirty}")

    problems = denials(
        "data.machine.branches.deny", {"repository_state": after.model_dump(mode="json")}
    )
    problems += environment_denials(environment)
    if problems:
        print("\nsync left something out of place:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
