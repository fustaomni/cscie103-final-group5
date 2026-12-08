# scripts/clone_port.py
"""clone:port: carry a checkout cut before a history rewrite into fresh worktrees (D.643).

WHY: a clone from before a rewrite republishes the old history on its next push, yet it may hold
work origin lacks. Each branch with such work, and each worktree with uncommitted work, has its
base found again in the rewritten history by commit-map/v1, and only its content difference is
applied in a fresh worktree of the same branch. No old commit or message is carried.

OBSERVED, NEVER CONCLUDED: each base and its rewritten counterpart are recorded as git and the
commit map report them; runs.clone_port decides, and nothing is written without --yes.
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from clone_retire import _origin_index, _paired
from command_outcome import announce
from content_tree import content_tree
from contract_base import Contract
from gitenv import git
from library_errors import ToolFailedError
from spine import decide, enforce, evaluate, reasons, refusal_code
from worktree_fill import add_filled, unprovisioned

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "clone:port"
SUBJECT = "clone_port"
POLICY = ROOT / "policies" / "runs" / "clone_port"
ENTRYPOINT = "data.runs.clone_port.deny"
WORKTREE = "worktree "
BRANCH = "branch refs/heads/"
# THE FRESH CLONE OWNS ITS INTEGRATION BRANCHES (D.671): they come from origin, never a port.
INTEGRATION = frozenset({"develop", "main"})
# WHERE A BRANCH LEFT DEVELOP IS READ FROM THESE REFLOGS, IN ORDER (D.681): they still record
# the tips develop had before a rewrite, which no commit id origin holds now can show.
FORK_SOURCES = ("origin/develop", "develop")
# A BRANCH CUT BELOW EVERY REFLOG TIP LEFT THIS DEVELOP (D.683): a rewrite never moves the old
# checkout's own develop, so its merge-base with the branch is where the branch's work starts.
PRE_REWRITE = "develop"


class Carried(Contract):
    """One branch holding work origin lacks or uncommitted work, and where its base lands."""

    branch: str
    tip: str
    worktree: str | None
    base: str
    rewritten: str | None
    dirty: bool
    commits: int
    # WHAT THE FRESH CLONE HOLDS OF IT (D.671): nothing, the same tree, or other content.
    held: Literal["absent", "same", "diverged"] = "absent"
    # WHERE THE BRANCH LEFT DEVELOP, AS THE OLD CHECKOUT'S REFLOG RECORDS IT (D.681).
    fork_point: str | None = None
    # A WORKTREE AN EARLIER PORT LEFT ON ANOTHER BASE, HOLDING EXACTLY THIS CONTENT (D.681).
    replaces: str | None = None
    replaces_branch: str | None = None


class ClonePort(Contract):
    """clone-port/v1: what a port carries out of a checkout, and into which fresh clone."""

    contract: Literal["clone-port/v1"] = "clone-port/v1"
    checkout: str
    fresh: str
    carried: tuple[Carried, ...]
    # ASKED TO CARRY A DIVERGED BRANCH BESIDE THE FRESH ONE (D.676), never over it.
    carry_diverged: bool = False


def _failed(what: str, stderr: str) -> ToolFailedError:
    return ToolFailedError(
        f"git {what} failed: {stderr.strip()}",
        remediation="run the same git command by hand in the checkout, then clone:port again",
        tool="git",
    )


def _branches(checkout: Path) -> dict[str, str]:
    """Each local branch and its tip."""
    listed = git(
        "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads", cwd=checkout
    )
    if listed.returncode != 0:
        raise _failed("for-each-ref", listed.stderr)
    return dict(line.split() for line in listed.stdout.splitlines())


def _worktrees(checkout: Path) -> dict[str, Path]:
    """Each branch checked out in a worktree registered to the checkout, and where."""
    found: dict[str, Path] = {}
    path: Path | None = None
    for line in git("worktree", "list", "--porcelain", cwd=checkout).stdout.splitlines():
        if line.startswith(WORKTREE):
            path = Path(line.removeprefix(WORKTREE))
        elif line.startswith(BRANCH) and path is not None:
            found[line.removeprefix(BRANCH)] = path
    return found


def _dirty(worktree: Path) -> bool:
    """Uncommitted or untracked work, or a status git could not give."""
    shown = git("status", "--porcelain", cwd=worktree)
    return shown.returncode != 0 or bool(shown.stdout.strip())


def _lacking(checkout: Path, tip: str) -> tuple[str, ...]:
    """The branch's commits origin lacks, oldest first, as the checkout last saw origin."""
    listed = git(
        "rev-list",
        "--reverse",
        "--not",
        "--remotes=origin",
        "--not",
        "--end-of-options",
        tip,
        cwd=checkout,
    )
    if listed.returncode != 0:
        raise _failed("rev-list", listed.stderr)
    return tuple(listed.stdout.split())


def _base(checkout: Path, tip: str, commits: tuple[str, ...]) -> str:
    """Where the branch's own work starts: the parent of its oldest commit origin lacks."""
    if not commits:
        return tip
    parent = git("rev-parse", "--verify", "--end-of-options", f"{commits[0]}^", cwd=checkout)
    if parent.returncode != 0:
        raise _failed("rev-parse", parent.stderr)
    return parent.stdout.strip()


def _fork_point(checkout: Path, tip: str) -> str | None:
    """Where the branch left develop, as a reflog of the old checkout records it (D.681)."""
    for source in FORK_SOURCES:
        found = git("merge-base", "--fork-point", "--end-of-options", source, tip, cwd=checkout)
        if found.returncode == 0 and found.stdout.strip():
            return found.stdout.strip()
    return None


def _merged_base(checkout: Path, tip: str, mapped: Callable[[tuple[str, ...]], bool]) -> str | None:
    """The branch's merge-base with the old develop, when the commit map holds it (D.683).

    Only a base the map holds, past which none of the branch's own commits is mapped: a base
    below a develop commit the branch merged would carry that commit as the branch's work.
    """
    found = git("merge-base", "--end-of-options", PRE_REWRITE, tip, cwd=checkout)
    base = found.stdout.strip() if found.returncode == 0 else ""
    if not base or not mapped((base,)):
        return None
    own = git("rev-list", "--no-merges", "--end-of-options", f"{base}..{tip}", cwd=checkout)
    if own.returncode != 0:
        raise _failed("rev-list", own.stderr)
    shas = tuple(own.stdout.split())
    return None if shas and mapped(shas) else base


def _snapshot(worktree: Path, index: Path) -> str:
    """A worktree's content tree as it stands, through its own temporary index (D.681)."""
    found = content_tree(worktree, index)
    if found is None:
        raise _failed("write-tree", f"{worktree} could not be read as one tree")
    return found


def _misplaced(
    checkout: Path,
    tip: str,
    worktree: Path | None,
    rewritten: str | None,
    placed: dict[str, Path],
    branch: str,
) -> tuple[str, str] | None:
    """A worktree an earlier port left on another base, holding the old content (D.681)."""
    if rewritten is None:
        return None
    for name in (branch, f"{branch}-carried"):
        where = placed.get(name)
        if where is None:
            continue
        head = git("rev-parse", "--verify", "HEAD", cwd=where)
        if head.returncode != 0 or head.stdout.strip() == rewritten:
            continue
        with tempfile.TemporaryDirectory() as scratch:
            mine = (
                _tree(checkout, tip)
                if worktree is None
                else _snapshot(worktree, Path(scratch) / "mine.index")
            )
            theirs = _snapshot(where, Path(scratch) / "theirs.index")
        if mine == theirs:
            return name, str(where)
    return None


def _tree(repo: Path, commit: str) -> str:
    """The tree a commit records: its content, whatever its parents or message."""
    found = git("rev-parse", "--end-of-options", f"{commit}^{{tree}}", cwd=repo)
    if found.returncode != 0:
        raise _failed("rev-parse", found.stderr)
    return found.stdout.strip()


def _contains(fresh: Path, tip: str, held: str) -> bool:
    """Whether the fresh branch already holds the old tip in its history (D.672)."""
    found = git("merge-base", "--is-ancestor", "--end-of-options", tip, held, cwd=fresh)
    if found.returncode == 0:
        return True
    if found.returncode in (1, 128):
        return False
    raise _failed("merge-base", found.stderr)


def _changes(repo: Path, tip: str, *excluded: str) -> frozenset[str]:
    """Each non-merge commit's stable patch-id: its change, whatever its id (D.675)."""
    limits = ("--not", *excluded, "--not") if excluded else ()
    shown = git("log", "-p", "--no-merges", *limits, "--end-of-options", tip, cwd=repo)
    if shown.returncode != 0:
        raise _failed("log", shown.stderr)
    summed = git("patch-id", "--stable", cwd=repo, stdin=shown.stdout)
    if summed.returncode != 0:
        raise _failed("patch-id", summed.stderr)
    return frozenset(line.split()[0] for line in summed.stdout.splitlines() if line.strip())


def _held(
    checkout: Path, fresh: Path, tip: str, held: str | None, dirty: bool
) -> Literal["absent", "same", "diverged"]:
    """Whether the fresh clone lacks the branch, holds its tree, or holds other content (D.671)."""
    if held is None:
        return "absent"
    # THE FRESH BRANCH HOLDS THE OLD TIP (D.672): it moved on from it, so nothing is lost.
    if not dirty and _contains(fresh, tip, held):
        return "same"
    if not dirty and _tree(checkout, tip) == _tree(fresh, held):
        return "same"
    # EVERY CHANGE IS HELD UNDER A NEW ID (D.675): a rewrite of messages keeps each patch-id.
    mine = frozenset[str]() if dirty else _changes(checkout, tip, "--remotes=origin")
    if mine and mine <= _changes(fresh, held):
        return "same"
    return "diverged"


def observe(checkout: Path, fresh: Path, *, carry_diverged: bool = False) -> ClonePort:
    """Every branch the port would carry, each base paired with its rewritten counterpart."""
    index = _origin_index(fresh) or {}
    worktrees = _worktrees(checkout)
    carried: list[Carried] = []
    holding = _branches(fresh)
    placed = _worktrees(fresh)

    def mapped(shas: tuple[str, ...]) -> bool:
        return bool(_paired(checkout, shas, index).pairs)

    for branch, tip in sorted(_branches(checkout).items()):
        if branch in INTEGRATION:
            continue
        worktree = worktrees.get(branch)
        dirty = worktree is not None and _dirty(worktree)
        commits = _lacking(checkout, tip)
        if not commits and not dirty:
            continue
        fork = _fork_point(checkout, tip) or _merged_base(checkout, tip, mapped)
        base = fork or _base(checkout, tip, commits)
        pairs = _paired(checkout, (base,), index).pairs
        rewritten = pairs[0].rewrite if pairs else None
        held = _held(checkout, fresh, tip, holding.get(branch), dirty)
        moved = (
            _misplaced(checkout, tip, worktree, rewritten, placed, branch)
            if held == "diverged"
            else None
        )
        carried.append(
            Carried(
                branch=branch,
                tip=tip,
                worktree=None if worktree is None else str(worktree),
                base=base,
                rewritten=rewritten,
                dirty=dirty,
                commits=len(commits),
                held=held,
                fork_point=fork,
                replaces=None if moved is None else moved[1],
                replaces_branch=None if moved is None else moved[0],
            )
        )
    return ClonePort(
        checkout=str(checkout),
        fresh=str(fresh),
        carried=tuple(carried),
        carry_diverged=carry_diverged,
    )


def _patch(checkout: Path, item: Carried, scratch: Path) -> str:
    """The content difference from the base: committed, staged, unstaged and untracked alike.

    A TEMPORARY INDEX (D.241) snapshots the worktree, so its own index is never read or written.
    """
    if item.worktree is None:
        shown = git("diff", "--binary", "--end-of-options", item.base, item.tip, cwd=checkout)
    else:
        where = Path(item.worktree)
        index = scratch / f"{item.tip}.index"
        for args in (("read-tree", "--end-of-options", item.tip), ("add", "-A")):
            done = git(*args, cwd=where, index=index)
            if done.returncode != 0:
                raise _failed(args[0], done.stderr)
        shown = git(
            "diff", "--cached", "--binary", "--end-of-options", item.base, cwd=where, index=index
        )
    if shown.returncode != 0:
        raise _failed("diff", shown.stderr)
    return shown.stdout


def _port(fresh: Path, item: Carried, patch: str) -> Path:
    """A fresh worktree of the branch at the rewritten base, the difference applied, uncommitted."""
    slug = item.branch.removeprefix("feature/").replace("/", "-")
    target = fresh.parent / f"{fresh.name}-{slug}"
    # THROUGH THE ONE FILL (D.500): no script but worktree_fill adds a worktree.
    failure = add_filled(fresh, target, item.branch, str(item.rewritten), unprovisioned)
    if failure:
        raise ToolFailedError(
            f"{item.branch} could not be added at {target}: {failure}",
            remediation="remove what was left at that path, then clone:port again",
            tool="git",
        )
    if patch:
        applied = git("apply", "--binary", cwd=target, stdin=patch)
        if applied.returncode != 0:
            raise _failed("apply", applied.stderr)
    return target


def _beside(item: Carried) -> Carried:
    """A diverged branch on its own -carried branch, so the fresh one is never written (D.676)."""
    return Carried(**(item.model_dump() | {"branch": f"{item.branch}-carried"}))


def _onto(item: Carried) -> Carried:
    """The branch a port writes: the one it replaces, its own, or its -carried twin (D.681)."""
    if item.replaces_branch is not None:
        return item.model_copy(update={"branch": item.replaces_branch})
    return item if item.held == "absent" else _beside(item)


def _vacate(fresh: Path, item: Carried) -> None:
    """Remove the misplaced worktree and its branch before the branch is ported again (D.681)."""
    for args in (
        ("worktree", "remove", "--force", str(item.replaces)),
        ("branch", "-D", "--end-of-options", item.branch),
    ):
        done = git(*args, cwd=fresh)
        if done.returncode != 0:
            raise _failed(args[1], done.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Carry the checkout's work into fresh worktrees with --yes, once runs.clone_port allows it."""
    parser = argparse.ArgumentParser(prog=COMMAND)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--fresh", type=Path, required=True)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--carry-diverged", action="store_true")
    args = parser.parse_args(argv)
    observed = observe(args.checkout, args.fresh, carry_diverged=args.carry_diverged)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = observed.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "port_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    if not args.yes:
        message = f"would carry {len(observed.carried)} branch(es) into {observed.fresh}"
        return enforce(announce(COMMAND, decision, "port_planned", message, data))
    # A HELD BRANCH STAYS AS IT IS (D.671); A DIVERGED ONE GOES BESIDE IT WHEN ASKED (D.676).
    porting = tuple(
        _onto(item)
        for item in observed.carried
        if item.held == "absent" or (item.held == "diverged" and observed.carry_diverged)
    )
    # A WORKTREE A PORT MISPLACED IS REPLACED UNASKED (D.681), ONCE ITS CONTENT IS PROVEN.
    porting += tuple(
        _onto(item)
        for item in observed.carried
        if item.replaces is not None and not observed.carry_diverged
    )
    with tempfile.TemporaryDirectory() as scratch:
        patches = [(item, _patch(args.checkout, item, Path(scratch))) for item in porting]
    for item, patch in patches:
        if item.replaces is not None:
            _vacate(args.fresh, item)
        _port(args.fresh, item, patch)
    message = f"carried {len(patches)} branch(es) into {observed.fresh}, nothing committed"
    return enforce(announce(COMMAND, decision, "ported", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
