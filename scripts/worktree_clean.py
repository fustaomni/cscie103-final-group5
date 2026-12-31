# scripts/worktree_clean.py
"""worktree:clean <slug> [--yes] <path>... -- remove named untracked files from a worktree (F.270).

WHY. A worktree holding an untracked file is dirty, so worktree:refresh refuses to merge develop
into it, and source:restore refuses an untracked path by design: it never drops a new file. A
file a finished run left behind, such as a stale evidence record, then pins the branch behind.

GROUNDED. `git clean -f -- <paths>` removes the untracked files the pathspec names and never a
tracked one. Without --yes nothing changes: the plan is reported, as source:restore reports.

ON THE SPINE. clean-plan/v1 records, per path, whether git tracks it, whether git lists it as an
untracked file, and whether it stays inside the worktree; spine.evaluate asks source.clean, which
refuses an empty list, a tracked path, a path that is not an untracked file and a path outside,
and decide and enforce turn that verdict into the exit. After removing, each path is observed
again, and one still present halts the run.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "worktree:clean"
USAGE = "usage: mise run run worktree:clean <slug|main> [--yes] <path>..."
# F.286: MAIN names the main checkout, which has no slug; any other slug names a sibling.
MAIN = "main"
SUBJECT = "clean_plan"
POLICY = ROOT / "policies" / "source" / "clean"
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


def resolved(slug: str, root: Path = ROOT) -> Path:
    """The worktree a slug names: MAIN is the main checkout, any other slug a sibling (F.286).

    git rev-parse --git-common-dir names the repository's shared .git from the main checkout or
    from any linked worktree, and its parent is the main checkout. A failed read names a path
    that does not exist, so main() halts with worktree_missing rather than cleaning elsewhere.
    """
    if slug != MAIN:
        from worktree import sibling_path

        return sibling_path(slug)
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root)
    if common.returncode != 0:
        return root / "unresolved-main-checkout"
    return Path(common.stdout.strip()).parent


def _halt(code: str, reason: str) -> int:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, code, reason, {}))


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
        return _halt("usage", USAGE)
    slug, paths = named[0], named[1:]
    if locate is None:
        locate = resolved
    root = locate(slug)
    if not root.is_dir():
        return _halt("worktree_missing", f"{root} does not exist, so {slug} has nothing to clean")
    plan = CleanPlan(paths=tuple(_state(root, path) for path in paths), apply=apply)
    data = plan.model_dump(mode="json")
    found = evaluate(plan, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "clean_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    present = [state.path for state in plan.paths]
    if not apply:
        message = f"would remove: {', '.join(present)}; pass --yes to remove"
        return enforce(announce(COMMAND, decision, "clean_previewed", message, data))
    removed = git("clean", "-f", "--", *present, cwd=root)
    if removed.returncode != 0:
        return _halt("clean_failed", removed.stderr.strip() or "git clean gave no error text")
    still = [path for path in present if _state(root, path).untracked]
    if still:
        return _halt("clean_incomplete", f"still present: {', '.join(still)}")
    return enforce(announce(COMMAND, decision, "cleaned", f"removed: {', '.join(present)}", data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
