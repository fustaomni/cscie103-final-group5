# scripts/clone_retire.py
"""clone:retire: retire a checkout cut before a history rewrite (D.639).

WHY: a clone from before a rewrite republishes the old history on its next pull and push, so it
is deleted with every worktree registered to it, but only once nothing in it would be lost.

OBSERVED, NEVER CONCLUDED: each worktree's status, each branch's commits origin lacks and the
stash are recorded as git reports them, an answer git cannot give counting as work to keep.
runs.clone_retire decides, and nothing is deleted without --yes.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from content_tree import content_tree
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, reasons, refusal_code

# THE PAIRING KEY clone:retire MATCHES COMMITS BY (D.637), kept here once F.216 removed the
# history:remap task that first declared it alongside the two contracts below.
KEY = "--format=%H %T %an <%ae> %ad"


class Pair(Contract):
    """A cited commit, as the trace writes it, and the commit a rewrite made of it."""

    cited: str
    rewrite: str


class CommitMap(Contract):
    """commit-map/v1: each HISTORY citation paired with its rewrite, or why it could not be."""

    CONTRACT_ID: ClassVar[str] = "commit-map/v1"

    contract: Literal["commit-map/v1"] = "commit-map/v1"
    pairs: tuple[Pair, ...]
    unmatched: tuple[str, ...]
    ambiguous: tuple[str, ...]


ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "clone_retire"
POLICY = ROOT / "policies" / "runs" / "clone_retire"
ENTRYPOINT = "data.runs.clone_retire.deny"
WORKTREE = "worktree "
BRANCH = "branch refs/heads/"

Index = dict[str, tuple[str, ...]]


class Worktree(Contract):
    """One worktree registered to the checkout, and whether it holds uncommitted work."""

    path: str
    dirty: bool
    # THE BRANCH IT HAS CHECKED OUT, AND WHETHER THE FRESH CLONE HOLDS ITS CONTENT (D.680).
    branch: str | None = None
    held: bool = False


class CheckoutRetire(Contract):
    """checkout-retire/v1: what retiring a checkout deletes, and the work it would lose."""

    contract: Literal["checkout-retire/v1"] = "checkout-retire/v1"
    checkout: str
    worktrees: tuple[Worktree, ...]
    unpushed: tuple[str, ...]
    stashed: bool
    # THE FRESH CLONE COMPARED AGAINST, AND THE UNPUSHED BRANCHES IT HOLDS BYTE FOR BYTE (D.680).
    fresh: str | None = None
    held: tuple[str, ...] = ()


def _worktrees(checkout: Path) -> tuple[Path, ...]:
    """Every worktree registered to the checkout, the checkout itself first."""
    lines = git("worktree", "list", "--porcelain", cwd=checkout).stdout.splitlines()
    return tuple(Path(line.removeprefix(WORKTREE)) for line in lines if line.startswith(WORKTREE))


def _dirty(worktree: Path) -> bool:
    """Uncommitted or untracked work, or a status git could not give."""
    shown = git("status", "--porcelain", cwd=worktree)
    return shown.returncode != 0 or bool(shown.stdout.strip())


def _refresh(checkout: Path) -> bool:
    """Fetch origin with pruning so its refs show what it holds now; nothing is ever pushed."""
    return git("fetch", "--prune", "--quiet", "origin", cwd=checkout).returncode == 0


def _origin_index(checkout: Path) -> Index | None:
    """Each commit origin holds, keyed by tree and author line as commit-map/v1 pairs them."""
    listed = git("log", KEY, "--date=raw", "--remotes=origin", cwd=checkout)
    if listed.returncode != 0:
        return None
    index: Index = {}
    for line in listed.stdout.splitlines():
        sha, key = line.split(" ", 1)
        index[key] = (*index.get(key, ()), sha)
    return index


def _paired(checkout: Path, commits: tuple[str, ...], index: Index) -> CommitMap:
    """commit-map/v1 over commits origin lacks by id; an ambiguous pair is still held."""
    if not commits:
        return CommitMap(pairs=(), unmatched=(), ambiguous=())
    shown = git(
        "log", "--no-walk=unsorted", KEY, "--date=raw", "--end-of-options", *commits, cwd=checkout
    )
    if shown.returncode != 0:
        return CommitMap(pairs=(), unmatched=commits, ambiguous=())
    pairs: list[Pair] = []
    unmatched: list[str] = []
    ambiguous: list[str] = []
    for line in shown.stdout.splitlines():
        sha, key = line.split(" ", 1)
        found = index.get(key, ())
        if len(found) == 1:
            pairs.append(Pair(cited=sha, rewrite=found[0]))
        elif found:
            ambiguous.append(sha)
        else:
            unmatched.append(sha)
    return CommitMap(pairs=tuple(pairs), unmatched=tuple(unmatched), ambiguous=tuple(ambiguous))


def _unpushed(checkout: Path) -> tuple[str, ...]:
    """Each branch holding a commit origin holds neither as it is nor as rewritten."""
    index = _origin_index(checkout) if _refresh(checkout) else None
    listed = git(
        "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads", cwd=checkout
    )
    held: list[str] = []
    for line in listed.stdout.splitlines():
        name, sha = line.split()
        lacking = git(
            "rev-list",
            "--not",
            "--remotes=origin",
            "--not",
            "--end-of-options",
            sha,
            cwd=checkout,
        )
        commits = tuple(lacking.stdout.split())
        if lacking.returncode != 0 or index is None or _paired(checkout, commits, index).unmatched:
            held.append(name)
    return tuple(held)


def _checked_out(checkout: Path) -> dict[Path, str]:
    """Each worktree registered to the checkout and the branch it has checked out (D.680)."""
    found: dict[Path, str] = {}
    path: Path | None = None
    for line in git("worktree", "list", "--porcelain", cwd=checkout).stdout.splitlines():
        if line.startswith(WORKTREE):
            path = Path(line.removeprefix(WORKTREE))
        elif line.startswith(BRANCH) and path is not None:
            found[path] = line.removeprefix(BRANCH)
    return found


def _tip_tree(checkout: Path, branch: str) -> str | None:
    """The tree a branch's tip records, or nothing when git cannot read it (D.680)."""
    shown = git(
        "rev-parse", "--verify", "--end-of-options", f"refs/heads/{branch}^{{tree}}", cwd=checkout
    )
    return shown.stdout.strip() if shown.returncode == 0 else None


def _kept(
    checkout: Path, worktree: Path | None, branch: str | None, placed: dict[str, Path]
) -> bool:
    """Whether the fresh clone's worktree of the branch, or its twin, holds this content (D.680)."""
    if branch is None:
        return False
    with tempfile.TemporaryDirectory() as scratch:
        mine = (
            _tip_tree(checkout, branch)
            if worktree is None
            else content_tree(worktree, Path(scratch) / "mine.index")
        )
        if not mine:
            return False
        for slot, name in enumerate((branch, f"{branch}-carried")):
            where = placed.get(name)
            if where is None:
                continue
            if mine == content_tree(where, Path(scratch) / f"{slot}.index"):
                return True
    return False


def observe(checkout: Path, fresh: Path | None = None) -> CheckoutRetire:
    """What retiring the checkout would delete, and every piece of work it would lose."""
    branches = _checked_out(checkout)
    placed: dict[str, Path] = {}
    if fresh is not None:
        placed = {name: path for path, name in _checked_out(fresh).items()}
    worktrees: list[Worktree] = []
    for path in _worktrees(checkout):
        branch = branches.get(path)
        dirty = _dirty(path)
        held = dirty and _kept(checkout, path, branch, placed)
        worktrees.append(Worktree(path=str(path), dirty=dirty, branch=branch, held=held))
    unpushed = _unpushed(checkout)
    where = {name: path for path, name in branches.items()}
    kept = tuple(name for name in unpushed if _kept(checkout, where.get(name), name, placed))
    stash = git("stash", "list", cwd=checkout)
    return CheckoutRetire(
        checkout=str(checkout),
        worktrees=tuple(worktrees),
        unpushed=unpushed,
        stashed=stash.returncode != 0 or bool(stash.stdout.strip()),
        fresh=None if fresh is None else str(fresh),
        held=kept,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Delete the checkout and its worktrees with --yes, once runs.clone_retire allows it."""
    parser = argparse.ArgumentParser(prog="clone:retire")
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--fresh", type=Path)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    observed = observe(args.checkout, args.fresh)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = observed.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "retire_refused")
        return enforce(announce("clone:retire", decision, code, reasons(found), data))
    if args.yes:
        for worktree in reversed(observed.worktrees):
            shutil.rmtree(worktree.path)
    code = "retired" if args.yes else "retire_planned"
    message = f"{observed.checkout} and its {len(observed.worktrees)} worktree(s): {code}"
    return enforce(announce("clone:retire", decision, code, message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
