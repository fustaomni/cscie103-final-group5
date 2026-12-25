# scripts/worktree_sweep.py
"""worktree:sweep [--yes] removes every finished worktree in one recorded run (F.224).

A worktree is finished only when it is not the main one, its folder is named for its feature
branch, it holds no uncommitted change, GitHub reports a merged pull request at its branch's tip
and origin/develop contains that tip. Every other worktree is kept and named with why: a dirty one
is active by definition, and one with no merged pull request is possibly active. runs.worktree_sweep
refuses any proposal that would remove the main, an unmerged or a dirty worktree, and removal goes
through worktree:remove's own guards, so git worktree remove and git branch -d still refuse to lose
work. A DRY RUN UNLESS --yes, as worktree:prune and branches:prune are.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, TypeAdapter

from command_outcome import announce
from contract_base import Contract, Reading
from deploy_dispatch import Gh, _gh
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict
from worktree import DEVELOP, cmd_remove, parse_worktrees

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "worktree:sweep"
SUBJECT = "worktree_sweep"
POLICY = ROOT / "policies" / "runs" / "worktree_sweep"
ENTRYPOINT = "data.runs.worktree_sweep.deny"
USAGE = "usage: mise run run worktree:sweep [--yes]"
FEATURE = "feature/"


class Worktree(Contract):
    """One registered worktree, observed: where it is, its branch, and what proves it finished."""

    path: str
    branch: str
    main: bool
    clean: bool
    merged_pr: bool
    contained: bool


class Kept(Contract):
    """A worktree the sweep leaves in place, named with why."""

    path: str
    branch: str
    reason: str


class SweepRequest(Contract):
    """worktree-sweep-request/v1: what worktree:sweep proposes, judged by runs.worktree_sweep."""

    CONTRACT_ID: ClassVar[str] = "worktree-sweep-request/v1"

    contract: Literal["worktree-sweep-request/v1"] = "worktree-sweep-request/v1"
    removals: tuple[Worktree, ...]
    kept: tuple[Kept, ...]
    execute: bool


class _Pull(Reading):
    """A merged pull request as gh reports it: the branch it came from and that branch's tip."""

    head: str = Field(alias="headRefName")
    tip: str = Field(alias="headRefOid")


PULLS = TypeAdapter(tuple[_Pull, ...])
Observe = Callable[[], tuple[Worktree, ...]]
Remove = Callable[[Worktree], int]


def observed(gh: Gh = _gh) -> tuple[Worktree, ...]:
    """Every worktree git registers, with the merged pull requests GitHub reports for it."""
    code, said = gh(
        ["pr", "list", "--state", "merged", "--limit", "2000", "--json", "headRefName,headRefOid"]
    )
    if code != 0:
        # NOT AN EXIT (ERR_LAYERS_EXIT_NOT_FROM_DECISION): main names the failure through halted.
        raise ValueError(f"the merged pull requests could not be read: {said.strip()}")
    merged = {(pull.head, pull.tip) for pull in PULLS.validate_json(said)}
    found: list[Worktree] = []
    for at, entry in enumerate(parse_worktrees()):
        path = entry["worktree"]
        branch = entry.get("branch", "").removeprefix("refs/heads/")
        tip = entry.get("HEAD", "")
        status = git("status", "--porcelain", cwd=path)
        held = git("merge-base", "--is-ancestor", "--end-of-options", tip, DEVELOP, cwd=ROOT)
        found.append(
            Worktree(
                path=path,
                branch=branch,
                main=at == 0,
                clean=status.returncode == 0 and not status.stdout.strip(),
                merged_pr=(branch, tip) in merged,
                contained=held.returncode == 0,
            )
        )
    return tuple(found)


def removed(one: Worktree) -> int:
    """worktree:remove's own guards remove it: git worktree remove, then branch -d once merged."""
    return cmd_remove(one.branch.removeprefix(FEATURE))


def kept_because(one: Worktree) -> str | None:
    """Why a worktree stays; None when it is finished and may be removed."""
    if one.main:
        return "the main worktree is never swept"
    if not one.branch.startswith(FEATURE):
        return "it has no feature branch to prove merged"
    if Path(one.path).name != f"{ROOT.name}-{one.branch.removeprefix(FEATURE)}":
        return "its folder is not named for its feature branch"
    if not one.clean:
        return "it holds uncommitted changes, so it is active"
    if not one.merged_pr:
        return "no merged pull request has its tip, so it is possibly active"
    if not one.contained:
        return "origin/develop does not contain its tip"
    return None


def main(
    argv: Sequence[str] | None = None,
    *,
    observe: Observe | None = None,
    remove: Remove | None = None,
) -> int:
    """worktree:sweep [--yes] -- observe, propose, judge, then report or remove."""
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg != "--yes" for arg in args):
        rejected = schema_verdict(SUBJECT, SweepRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    execute = "--yes" in args
    try:
        seen = (observe or observed)()
    except (SystemExit, ValueError) as unreadable:
        reason = f"the worktrees could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    removals: list[Worktree] = []
    kept: list[Kept] = []
    for one in seen:
        why = kept_because(one)
        if why is None:
            removals.append(one)
        else:
            kept.append(Kept(path=one.path, branch=one.branch, reason=why))
    request = SweepRequest(removals=tuple(removals), kept=tuple(kept), execute=execute)
    data = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "sweep_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    named = ", ".join(one.path for one in removals) or "nothing"
    left = "; ".join(f"{one.path} kept: {one.reason}" for one in kept) or "none"
    if not execute:
        message = f"would remove {named}; kept {len(kept)}: {left}; run with --yes to remove"
        return enforce(announce(COMMAND, decision, "sweep_planned", message, data))
    remover = remove or removed
    failed = [one.path for one in removals if remover(one) != 0]
    if failed:
        reason = f"worktree:remove refused {', '.join(failed)}, so they are still registered"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "sweep_incomplete", reason, data))
    message = f"removed {named}; kept {len(kept)}: {left}"
    return enforce(announce(COMMAND, decision, "swept", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
