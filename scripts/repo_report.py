# scripts/repo_report.py
"""Repository state, observed by a task as typed evidence (D.16).

NOT TEXT. git status --porcelain=v1 -z is the stable, machine-readable form:
NUL-separated records of a two-character status and a path, with a rename or
copy carrying its original path as a second record -- which a line-based reader
of the human output gets wrong. Each worktree's changes, its position against
origin/develop and the long-lived branches' positions become typed fields, and
every verdict is a boolean computed from them.

RECORDED. The task's outcome is appended to the run ledger, from day one.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import Field, NonNegativeInt
from securesystemslib.signer import Signer

from command_outcome import CommandOutcome
from contract_base import Contract
from gitenv import git
from library_errors import ToolFailedError
from repo_state import Position, Worktree, gather
from run_ledger import append, resolve

ROOT = Path(__file__).resolve().parent.parent
BASE = "origin/develop"


class _Strict(Contract):
    """This module's own data: a Contract, frozen, closed and strict (D.147)."""


class Change(_Strict):
    status: str = Field(min_length=2, max_length=2)
    path: str = Field(min_length=1)
    original_path: str | None = None


class WorktreeReport(_Strict):
    path: str
    branch: str | None
    is_main: bool
    ahead_of_develop: NonNegativeInt
    behind_develop: NonNegativeInt
    changes: tuple[Change, ...]


class BranchPosition(_Strict):
    name: str
    position: Position


class ReportVerdicts(_Strict):
    every_worktree_clean: bool
    no_worktree_behind_develop: bool
    long_lived_branches_in_sync: bool


class RepositoryReport(_Strict):
    """repository-state/v1."""

    contract: Literal["repository-state/v1"] = "repository-state/v1"
    worktrees: tuple[WorktreeReport, ...]
    long_lived: tuple[BranchPosition, ...]
    # WORKTREES GIT MARKS PRUNABLE (D.443): registered, their directories gone. Named here, never
    # counted, since a count for a directory that is gone would be invented evidence.
    prunable: tuple[str, ...] = ()
    verdicts: ReportVerdicts


def parse_porcelain(raw: str) -> tuple[Change, ...]:
    """Records of `git status --porcelain=v1 -z`; a rename or copy takes two."""
    tokens = raw.split("\0")
    changes: list[Change] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        status, path = token[:2], token[3:]
        original = None
        if status[0] in "RC":
            original = tokens[index]
            index += 1
        changes.append(Change(status=status, path=path, original_path=original))
    return tuple(changes)


def _count(cwd: Path, revisions: str) -> int:
    """How many commits revisions selects in cwd; a failed or unreadable count is refused.

    GIT'S EXIT CODE IS READ BEFORE ITS OUTPUT (F.179): a rev-list that failed may print nothing,
    or a warning, and int() over that would name neither the worktree, the revisions nor git's
    own reason.
    """
    counted = git("rev-list", "--count", "--end-of-options", revisions, cwd=cwd)
    answered = counted.stdout.strip()
    if counted.returncode != 0 or not answered.isdigit():
        reason = counted.stderr.strip() or f"it answered {answered!r}"
        raise ToolFailedError(
            f"git rev-list --count {revisions} failed in {cwd}: {reason}",
            remediation="Read git's reason, repair that worktree, then run repo:state again.",
            tool="git",
        )
    return int(answered)


def _observed(worktree: Worktree) -> WorktreeReport | None:
    """One worktree as evidence, or None when its directory vanished while it was observed.

    A VANISHED DIRECTORY IS PRUNABLE (D.492): git listed the worktree, then another process
    removed it before anything ran inside. Only a directory that is gone is excused; any other
    failure to start git there still raises.
    """
    try:
        return WorktreeReport(
            path=str(worktree.path),
            branch=worktree.branch,
            is_main=worktree.is_main,
            ahead_of_develop=_count(worktree.path, f"{BASE}..HEAD"),
            behind_develop=_count(worktree.path, f"HEAD..{BASE}"),
            changes=parse_porcelain(
                git(
                    "status", "--porcelain=v1", "-z", "--untracked-files=all", cwd=worktree.path
                ).stdout
            ),
        )
    except FileNotFoundError:
        if worktree.path.exists():
            raise
        return None


def observe(root: Path = ROOT) -> RepositoryReport:
    """Every worktree and every long-lived branch, as typed evidence."""
    state = gather(root)
    observed = [
        (worktree, _observed(worktree)) for worktree in state.worktrees if not worktree.prunable
    ]
    worktrees = tuple(report for _, report in observed if report is not None)
    vanished = tuple(str(worktree.path) for worktree, report in observed if report is None)
    gone = tuple(str(worktree.path) for worktree in state.worktrees if worktree.prunable)
    long_lived = tuple(
        BranchPosition(name=branch.name, position=branch.position)
        for branch in state.branches
        if branch.name in state.long_lived
    )
    return RepositoryReport(
        worktrees=worktrees,
        long_lived=long_lived,
        prunable=gone + vanished,
        verdicts=ReportVerdicts(
            every_worktree_clean=all(not worktree.changes for worktree in worktrees),
            no_worktree_behind_develop=all(worktree.behind_develop == 0 for worktree in worktrees),
            long_lived_branches_in_sync=all(branch.position == "in_sync" for branch in long_lived),
        ),
    )


def main(
    ledger: Path | None = None,
    signer: Signer | Literal["published"] | None = "published",
) -> int:
    """repo:state -- observe, record the run, and report as a command-outcome envelope."""
    report = observe(ROOT)
    outcome = CommandOutcome.model_validate(
        {
            "command": "repo:state",
            "outcome": "success",
            "code": "state_observed",
            "message": (
                f"{len(report.worktrees)} worktree(s), "
                f"{len(report.long_lived)} long-lived branch(es)"
            ),
            "data": report.model_dump(mode="json"),
        }
    )
    append(outcome, ledger=ledger, signer=resolve(signer))
    print(json.dumps(outcome.model_dump(), indent=2))
    return outcome.exit_code


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
