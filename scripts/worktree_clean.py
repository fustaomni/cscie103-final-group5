# scripts/worktree_clean.py
"""worktree:clean <slug> [--yes] <path>... -- remove named untracked files from a worktree (F.270).

WHY. A worktree holding an untracked file is dirty, so worktree:refresh refuses to merge develop
into it, and source:restore refuses an untracked path by design: it never drops a new file. A
file a finished run left behind, such as a stale evidence record, then pins the branch behind.

GROUNDED. `git clean -f -- <paths>` removes the untracked files the pathspec names and never a
tracked one. Without --yes nothing changes: the plan is reported, as source:restore reports.

THE PAIR. clean-plan/v1 records, per path, whether git tracks it, whether git lists it as an
untracked file, and whether it stays inside the worktree; source.clean refuses an empty list, a
tracked path, a path that is not an untracked file and a path outside. After removing, each path
is observed again, and one still present is a failure.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath
from typing import ClassVar, Literal

from pydantic import JsonValue

from command_outcome import CommandOutcome
from contract_base import Contract
from gitenv import git
from opa import denials

COMMAND = "worktree:clean"
USAGE = "usage: mise run run worktree:clean <slug> [--yes] <path>..."
ENTRYPOINT = "data.source.clean.deny"


class CleanState(Contract):
    """One named path: whether git tracks it, lists it as untracked, and keeps it inside."""

    path: str
    tracked: bool
    untracked: bool
    inside: bool


class CleanPlan(Contract):
    """clean-plan/v1: what a clean would remove, observed before it acts."""

    CONTRACT_ID: ClassVar[str] = "clean-plan/v1"

    contract: Literal["clean-plan/v1"] = "clean-plan/v1"
    paths: tuple[CleanState, ...]
    apply: bool


def _inside(path: str) -> bool:
    named = PurePosixPath(path)
    return bool(path) and not named.is_absolute() and ".." not in named.parts


def _state(root: Path, path: str) -> CleanState:
    if not _inside(path):
        return CleanState(path=path, tracked=False, untracked=False, inside=False)
    tracked = git("ls-files", "--error-unmatch", "--", path, cwd=root).returncode == 0
    listed = git("ls-files", "--others", "--exclude-standard", "--", path, cwd=root)
    untracked = path in listed.stdout.splitlines()
    return CleanState(path=path, tracked=tracked, untracked=untracked, inside=True)


def _report(outcome: str, code: str, message: str, data: dict[str, JsonValue]) -> int:
    envelope = CommandOutcome.model_validate(
        {"command": COMMAND, "outcome": outcome, "code": code, "message": message, "data": data}
    )
    print(json.dumps(envelope.model_dump(), indent=2))
    return envelope.exit_code


def main(
    argv: Sequence[str] | None = None,
    *,
    locate: Callable[[str], Path] | None = None,
) -> int:
    """Resolve the slug to its worktree, then remove the named untracked files there."""
    args = list(sys.argv[1:] if argv is None else argv)
    apply = "--yes" in args
    named = [arg for arg in args if arg != "--yes"]
    if not named:
        return _report("refused", "usage", USAGE, {})
    slug, paths = named[0], named[1:]
    if locate is None:
        from worktree import sibling_path

        locate = sibling_path
    root = locate(slug)
    if not root.is_dir():
        reason = f"{root} does not exist, so worktree:clean {slug} has nothing to clean"
        return _report("refused", "worktree_missing", reason, {})
    plan = CleanPlan(paths=tuple(_state(root, path) for path in paths), apply=apply)
    data = plan.model_dump(mode="json")
    problems = denials(ENTRYPOINT, {"clean_plan": data})
    if problems:
        return _report("refused", "clean_refused", "; ".join(problems), data)
    present = [state.path for state in plan.paths]
    if not apply:
        message = f"would remove: {', '.join(present)}; pass --yes to remove"
        return _report("success", "clean_previewed", message, data)
    removed = git("clean", "-f", "--", *present, cwd=root)
    if removed.returncode != 0:
        return _report("failed", "clean_failed", removed.stderr.strip(), data)
    still = [path for path in present if _state(root, path).untracked]
    if still:
        return _report("failed", "clean_incomplete", f"still present: {', '.join(still)}", data)
    return _report("success", "cleaned", f"removed: {', '.join(present)}", data)


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
