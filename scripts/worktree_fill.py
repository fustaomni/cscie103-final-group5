# scripts/worktree_fill.py
"""A new worktree is added unfilled, provisioned, then filled, so no ref moves first (D.500).

git worktree add finishes a new worktree with reset --hard: a ref transaction run inside the
new worktree once its files exist. The reference-transaction hook then needs that worktree's
environment, which does not exist yet, and git aborts the add. --no-checkout skips the reset;
provision gives the worktree its environment; read-tree --reset -u then writes the index and
the files from HEAD and moves no ref, so no transaction runs before the environment is there.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from gitenv import git

Provision = Callable[[Path], None]


def add_filled(
    root: Path,
    path: Path,
    branch: str | None,
    revision: str,
    provision: Provision,
    *,
    adopt: bool = False,
) -> str | None:
    """Add path at revision unfilled, provision it, then fill it: why it failed, or None.

    ONE OF GIT'S THREE MODES, NEVER A FREE-FORM OPTION (D.267): the existing branch named by
    revision checked out as it stands when adopt is set (F.149), detached at the revision when
    branch is None, otherwise on that new branch, handed to git as -b's value.
    """
    mode: tuple[str, ...] = () if adopt else ("--detach",) if branch is None else ("-b", branch)
    added = git(
        "worktree",
        "add",
        "--no-checkout",
        *mode,
        "--end-of-options",
        str(path),
        revision,
        cwd=root,
    )
    if added.returncode != 0:
        return f"the worktree was not added: {added.stderr.strip()}"
    provision(path)
    filled = git("read-tree", "--reset", "-u", "HEAD", cwd=path)
    if filled.returncode != 0:
        return f"the worktree was not filled: {filled.stderr.strip()}"
    return None


def unprovisioned(path: Path) -> None:
    """For a worktree whose files need nothing before them: no ref moves until it is set up."""
    del path
