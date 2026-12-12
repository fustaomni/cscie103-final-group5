# scripts/content_tree.py
"""A worktree's content as one tree id, read through its own temporary index (D.680).

WHY: two checkouts hold the same work exactly when their content trees agree, and a temporary
index reads a worktree, tracked and untracked alike, without touching the index it already has.
"""

from __future__ import annotations

from pathlib import Path

from gitenv import git


def content_tree(worktree: Path, index: Path) -> str | None:
    """The worktree's tracked and untracked content as a tree id; None when git cannot read it."""
    for args in (("read-tree", "--end-of-options", "HEAD"), ("add", "--all")):
        if git(*args, cwd=worktree, index=index).returncode != 0:
            return None
    written = git("write-tree", cwd=worktree, index=index)
    return written.stdout.strip() if written.returncode == 0 else None
