# scripts/worktree_apply.py
"""worktree:apply <slug> <spec.toml | -> -- source:apply aimed at a sibling worktree (D.374).

WHY. A refresh can stop with conflict markers in mise.toml itself, and then mise cannot start in
that worktree, so no task, source:apply included, can run there. git -C answers the same need for
git: run as if started in another directory. worktree:conflicts and worktree:continue already work
on a worktree by slug from the main checkout; this is the edit between them.

NOTHING IS RE-IMPLEMENTED: source_apply.main runs with the worktree as its root, so the same
policy, line limit, all-or-nothing write and claim apply, and its envelope still says source:apply.
The slug is resolved, and refused if it names no worktree, before the spec is read.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

import source_apply
from command_outcome import announce
from spine import enforce, halted

COMMAND = "worktree:apply"
USAGE = "usage: mise run run worktree:apply <slug> <spec.toml | ->"


def main(
    argv: Sequence[str] | None = None,
    *,
    locate: Callable[[str], Path] | None = None,
    stdin: TextIO | None = None,
) -> int:
    """Resolve the slug to its worktree, then apply the spec there, from here."""
    from worktree import sibling_path

    args = list(sys.argv[1:] if argv is None else argv)
    where = locate or sibling_path
    policy = (source_apply.SUBJECT, source_apply.ENTRYPOINT, source_apply.POLICY)
    if len(args) != 2:
        stopped = halted(*policy, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    slug, spec = args
    path = where(slug)
    if not path.is_dir():
        reason = f"{path} does not exist, so worktree:apply {slug} has nowhere to apply"
        stopped = halted(*policy, reason)
        return enforce(announce(COMMAND, stopped, "worktree_missing", reason, {}))
    return source_apply.main([spec], root=path, stdin=stdin)


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
