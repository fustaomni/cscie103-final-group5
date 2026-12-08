# scripts/merge_state.py
"""worktree:conflicts and worktree:continue -- a stopped merge's conflicts as data, and its
merge commit recorded only once resolved (D.30, D.31, D.298), on the spine.

GROUNDED. Conflicted files come from `git diff --name-only --diff-filter=U`; whether an
operation is in progress from git's own state -- rebase-merge, rebase-apply, MERGE_HEAD --
located with `git rev-parse --git-path`, because in a worktree .git is a file. Leftover
markers are "the single most common way to ship a broken merge", so a continue is judged
first: continue-plan/v1 by runs.worktree_continue, which accepts only a merge (D.298: a
refresh merges, never rebases). Only then are the paths staged and `git commit -m` run with a
message naming the branch's plan step (D.373) and GIT_EDITOR=true, so no editor ever opens and
commit-msg accepts the merge commit. A merge stops once, so the result is
observed again: concluded, or failed.

A MARKER IS ANY LINE THAT LOOKS LIKE ONE, as git's own `diff --check` judges leftovers: a
line beginning with one of the four seven-character markers, alone or before a space. The
first port of this module counted whole blocks only, so a lone line passed.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import PositiveInt

import machine_trust
from command_outcome import announce
from contract_base import Contract
from gitenv import git, scrubbed_env
from plan_files import branch_steps, merge_message
from spine import Decision, decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "worktree_continue"
POLICY = ROOT / "policies" / "runs" / "worktree_continue"
ENTRYPOINT = "data.runs.worktree_continue.deny"
# MERGE:ABORT HAS ITS OWN JUDGE (D.361): it refuses what continue would refuse differently.
ABORT_SUBJECT = "merge_abort"
ABORT_POLICY = ROOT / "policies" / "runs" / "merge_abort"
ABORT_ENTRYPOINT = "data.runs.merge_abort.deny"
# REBASE:ABANDON HAS ITS OWN JUDGE (D.475): only a rebase stopped before D.298 is left.
REBASE_SUBJECT = "rebase_abandon"
REBASE_POLICY = ROOT / "policies" / "runs" / "rebase_abandon"
REBASE_ENTRYPOINT = "data.runs.rebase_abandon.deny"
OURS, BASE, SEPARATOR, THEIRS = "<<<<<<<", "|||||||", "=======", ">>>>>>>"
MARKERS = (OURS, BASE, SEPARATOR, THEIRS)
CONTEXT = 3
USAGE = (
    "usage: mise run run worktree:conflicts <slug> | worktree:continue <slug>"
    " | merge:abort <slug> | rebase:abandon <slug>"
)
Operation = Literal["rebase", "merge", "none"]


class _Frozen(Contract):
    """This module's own data: a Contract, frozen, closed and strict (D.147)."""


class Block(_Frozen):
    first_line: PositiveInt
    last_line: PositiveInt
    ours: tuple[str, ...]
    base: tuple[str, ...] | None
    theirs: tuple[str, ...]
    context_before: tuple[str, ...]
    context_after: tuple[str, ...]


class ConflictFile(_Frozen):
    path: str
    blocks: tuple[Block, ...]


class ConflictReport(_Frozen):
    """conflict-report/v1: the operation in progress and every conflict block."""

    contract: Literal["conflict-report/v1"] = "conflict-report/v1"
    operation: Operation
    files: tuple[ConflictFile, ...]


class ContinuePlan(_Frozen):
    """continue-plan/v1: what a continue would act on, observed before it acts."""

    contract: Literal["continue-plan/v1"] = "continue-plan/v1"
    operation: Operation
    unmerged: tuple[str, ...]
    with_markers: tuple[str, ...]
    # A TRACKED EDIT MADE AFTER THE MERGE STOPPED (D.294): neither unmerged nor staged, so a
    # conclusion would leave it out of the merge commit without a word. It is refused, named.
    unstaged: tuple[str, ...] = ()


class ContinueResult(_Frozen):
    outcome: Literal["finished", "paused", "refused", "failed"]
    message: str
    plan: ContinuePlan
    after: ConflictReport
    decision: Decision


class AbortPlan(_Frozen):
    """abort-plan/v1: what an abort would abandon, and every pointer it must leave alone."""

    contract: Literal["abort-plan/v1"] = "abort-plan/v1"
    operation: Operation
    head: str
    branch: str
    reflog: tuple[str, ...]


class AbortResult(_Frozen):
    outcome: Literal["aborted", "refused", "failed"]
    message: str
    plan: AbortPlan
    after: ConflictReport
    decision: Decision


def _operation(path: Path) -> Operation:
    for name, operation in (
        ("rebase-merge", "rebase"),
        ("rebase-apply", "rebase"),
        ("MERGE_HEAD", "merge"),
    ):
        located = git("rev-parse", "--git-path", name, cwd=path).stdout.strip()
        if located and (path / located).exists():
            return "rebase" if operation == "rebase" else "merge"
    return "none"


def _unmerged(path: Path) -> tuple[str, ...]:
    listed = git("diff", "--name-only", "-z", "--diff-filter=U", cwd=path).stdout
    # NUL, named explicitly: `git -z` separates paths with \x00, so a path can hold anything.
    return tuple(name for name in listed.split("\x00") if name)


def _blocks(lines: list[str]) -> tuple[Block, ...]:
    blocks: list[Block] = []
    index = 0
    while index < len(lines):
        if not lines[index].startswith(OURS):
            index += 1
            continue
        start = index
        ours: list[str] = []
        base: list[str] | None = None
        theirs: list[str] = []
        side = "ours"
        index += 1
        while index < len(lines) and not lines[index].startswith(THEIRS):
            line = lines[index]
            if side == "ours" and line.startswith(BASE):
                side, base = "base", []
            elif side in ("ours", "base") and line.startswith(SEPARATOR):
                side = "theirs"
            elif side == "ours":
                ours.append(line)
            elif side == "base" and base is not None:
                base.append(line)
            else:
                theirs.append(line)
            index += 1
        end = min(index, len(lines) - 1)
        blocks.append(
            Block(
                first_line=start + 1,
                last_line=end + 1,
                ours=tuple(ours),
                base=None if base is None else tuple(base),
                theirs=tuple(theirs),
                context_before=tuple(lines[max(0, start - CONTEXT) : start]),
                context_after=tuple(lines[end + 1 : end + 1 + CONTEXT]),
            )
        )
        index += 1
    return tuple(blocks)


def _text(path: Path, name: str) -> list[str]:
    return (path / name).read_text(encoding="utf-8", errors="replace").splitlines()


def _is_marker(line: str) -> bool:
    """git's diff --check rule: a line beginning like a conflict marker, alone or spaced."""
    return any(line == m or line.startswith(m + " ") for m in MARKERS)


def _marked(path: Path, name: str) -> bool:
    return (path / name).is_file() and any(_is_marker(line) for line in _text(path, name))


def conflicts(path: Path) -> ConflictReport:
    """The operation in progress at `path`, and each unmerged file's conflict blocks."""
    files = tuple(
        ConflictFile(path=name, blocks=_blocks(_text(path, name)))
        for name in _unmerged(path)
        if (path / name).is_file()
    )
    return ConflictReport(operation=_operation(path), files=files)


def plan_continue(path: Path) -> ContinuePlan:
    unmerged = _unmerged(path)
    with_markers = tuple(name for name in unmerged if _marked(path, name))
    listed = git("diff", "--name-only", "-z", cwd=path).stdout.split("\0")
    unstaged = tuple(sorted(name for name in listed if name and name not in unmerged))
    return ContinuePlan(
        operation=_operation(path),
        unmerged=unmerged,
        with_markers=with_markers,
        unstaged=unstaged,
    )


def _failed(path: Path, plan: ContinuePlan, message: str) -> ContinueResult:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, message)
    return ContinueResult(
        outcome="failed", message=message, plan=plan, after=conflicts(path), decision=stopped
    )


def merge_steps(path: Path, slug: str) -> tuple[str, ...]:
    """Every step the worktree's own plan builds on its branch (D.458)."""
    return branch_steps(f"feature/{slug}", path)


def continue_merge(path: Path, steps: tuple[str, ...]) -> ContinueResult:
    """Record a resolved merge's commit, naming `step`; refuse markers left, or no merge at all."""
    plan = plan_continue(path)
    found = evaluate(plan, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return ContinueResult(
            outcome="refused",
            message=reasons(found),
            plan=plan,
            after=conflicts(path),
            decision=decision,
        )
    if plan.unmerged:
        staged = git("add", "--", *plan.unmerged, cwd=path)
        if staged.returncode != 0:
            return _failed(path, plan, staged.stderr.strip() or "git add failed")
    # GITENV'S SCRUBBED ENVIRONMENT, plus GIT_EDITOR=true: it outranks core.editor, so no editor
    # ever opens. THE MESSAGE NAMES THE STEP (D.373): git's own names none, and commit-msg holds it.
    # TRUSTED BEFORE THE COMMIT (D.451): commit-msg runs mise, which loads every config this
    # merge changed, so each is trusted first at the content the merged commit holds.
    machine_trust.trust_merged(path)
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=path).stdout.strip()
    concluded = subprocess.run(
        ["git", "commit", "-m", merge_message(branch, steps)],
        cwd=path,
        env={**scrubbed_env(), "GIT_EDITOR": "true"},
        capture_output=True,
        text=True,
        check=False,
    )
    after = conflicts(path)
    if concluded.returncode != 0 or after.operation != "none":
        reason = (concluded.stderr or concluded.stdout).strip() or "the merge was not concluded"
        return _failed(path, plan, reason)
    return ContinueResult(
        outcome="finished", message="merge concluded", plan=plan, after=after, decision=decision
    )


def _pointers(path: Path) -> tuple[str, str, tuple[str, ...]]:
    """HEAD's commit, the branch HEAD names, and every commit that branch's reflog names."""
    head = git("rev-parse", "HEAD", cwd=path).stdout.strip()
    branch = git("symbolic-ref", "-q", "HEAD", cwd=path).stdout.strip()
    logged = git("reflog", "show", "--format=%H", branch, cwd=path).stdout if branch else ""
    return head, branch, tuple(sorted(set(logged.split())))


def plan_abort(path: Path) -> AbortPlan:
    head, branch, reflog = _pointers(path)
    return AbortPlan(operation=_operation(path), head=head, branch=branch, reflog=reflog)


def _abort_failed(path: Path, plan: AbortPlan, message: str) -> AbortResult:
    stopped = halted(ABORT_SUBJECT, ABORT_ENTRYPOINT, ABORT_POLICY, message)
    return AbortResult(
        outcome="failed", message=message, plan=plan, after=conflicts(path), decision=stopped
    )


def abort_merge(path: Path) -> AbortResult:
    """Abandon a held merge; refuse anything else, a rebase above all (D.361).

    LINEAGE IS NEVER REWRITTEN. `git merge --abort` discards the uncommitted result and, as
    git's own t7609 asserts, leaves HEAD where it was; this re-observes HEAD, the branch and
    the commits its reflog names, and fails the run if any of them moved. No reset is called.
    """
    plan = plan_abort(path)
    found = evaluate(plan, ABORT_SUBJECT, ABORT_POLICY, ABORT_ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return AbortResult(
            outcome="refused",
            message=reasons(found),
            plan=plan,
            after=conflicts(path),
            decision=decision,
        )
    aborted = git("merge", "--abort", cwd=path)
    after = conflicts(path)
    if aborted.returncode != 0 or after.operation != "none":
        return _abort_failed(path, plan, aborted.stderr.strip() or "the merge was not abandoned")
    if _pointers(path) != (plan.head, plan.branch, plan.reflog):
        return _abort_failed(path, plan, "a pointer moved while the merge was abandoned")
    message = "merge abandoned: HEAD, the branch and its reflog are where they were"
    return AbortResult(
        outcome="aborted", message=message, plan=plan, after=after, decision=decision
    )


def _rebase_origin(path: Path) -> tuple[str, str]:
    """The branch a stopped rebase began from and its tip then, as git itself recorded them."""
    for state in ("rebase-merge", "rebase-apply"):
        located = git("rev-parse", "--git-path", state, cwd=path).stdout.strip()
        folder = path / located
        name, began = folder / "head-name", folder / "orig-head"
        if name.is_file() and began.is_file():
            branch = name.read_text(encoding="utf-8").strip()
            return branch, began.read_text(encoding="utf-8").strip()
    return "", ""


def plan_abandon(path: Path) -> AbortPlan:
    """What abandoning would leave: the branch a stopped rebase began from, its tip and reflog."""
    branch, began = _rebase_origin(path)
    if not branch:
        return plan_abort(path)
    logged = git("reflog", "show", "--format=%H", branch, cwd=path).stdout
    reflog = tuple(sorted(set(logged.split())))
    return AbortPlan(operation=_operation(path), head=began, branch=branch, reflog=reflog)


def _abandon_failed(path: Path, plan: AbortPlan, message: str) -> AbortResult:
    stopped = halted(REBASE_SUBJECT, REBASE_ENTRYPOINT, REBASE_POLICY, message)
    return AbortResult(
        outcome="failed", message=message, plan=plan, after=conflicts(path), decision=stopped
    )


def abandon_rebase(path: Path) -> AbortResult:
    """Abandon a rebase stopped before D.298; refuse a merge or nothing in progress (D.475).

    LINEAGE IS NEVER REWRITTEN. `git rebase --abort`, the one rebase D.297 permits, puts HEAD
    back on the branch the rebase began from, at the tip git recorded in orig-head; this
    re-observes HEAD, that branch and the commits its reflog names, and fails the run if any
    differ from what was recorded before. No reset is called.
    """
    plan = plan_abandon(path)
    found = evaluate(plan, REBASE_SUBJECT, REBASE_POLICY, REBASE_ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        return AbortResult(
            outcome="refused",
            message=reasons(found),
            plan=plan,
            after=conflicts(path),
            decision=decision,
        )
    aborted = git("rebase", "--abort", cwd=path)
    after = conflicts(path)
    if aborted.returncode != 0 or after.operation != "none":
        reason = aborted.stderr.strip() or "the rebase was not abandoned"
        return _abandon_failed(path, plan, reason)
    if _pointers(path) != (plan.head, plan.branch, plan.reflog):
        return _abandon_failed(path, plan, "HEAD is not back on its branch, unmoved")
    message = "rebase abandoned: HEAD is on its branch, whose tip and reflog are where they were"
    return AbortResult(
        outcome="aborted", message=message, plan=plan, after=after, decision=decision
    )


def main(argv: Sequence[str] | None = None) -> int:
    """worktree:conflicts <slug> | worktree:continue <slug> | merge:abort <slug>."""
    from worktree import sibling_path

    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] not in ("conflicts", "continue", "abort", "abandon"):
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce("worktree:continue", stopped, "usage", USAGE, {}))
    verb, slug = args
    commands = {"abort": "merge:abort", "abandon": "rebase:abandon"}
    command = commands.get(verb, f"worktree:{verb}")
    path = sibling_path(slug)
    if not path.exists():
        reason = f"{path} does not exist"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(command, stopped, "worktree_missing", reason, {}))
    if verb == "conflicts":
        report = conflicts(path)
        read = decide(schema_verdict(SUBJECT, ConflictReport, None))
        count = sum(len(f.blocks) for f in report.files)
        message = f"{report.operation}: {count} block(s) in {len(report.files)} file(s)"
        data = report.model_dump(mode="json")
        return enforce(announce(command, read, "conflicts_read", message, data))
    if verb == "abandon":
        left = abandon_rebase(path)
        outcome = (
            refusal_code(left.decision, "rebase_abandon_refused")
            if left.outcome == "refused"
            else f"rebase_{left.outcome}"
        )
        kept = left.model_dump(mode="json")
        return enforce(announce(command, left.decision, outcome, left.message, kept))
    if verb == "abort":
        abandoned = abort_merge(path)
        verdict = (
            refusal_code(abandoned.decision, "merge_abort_refused")
            if abandoned.outcome == "refused"
            else f"merge_{abandoned.outcome}"
        )
        found = abandoned.model_dump(mode="json")
        return enforce(announce(command, abandoned.decision, verdict, abandoned.message, found))
    steps = merge_steps(path, slug)
    if not steps:
        reason = f"no plan step in {path} names feature/{slug}, so no merge names one"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(command, stopped, "step_unknown", reason, {}))
    result = continue_merge(path, steps)
    code = (
        refusal_code(result.decision, "merge_refused")
        if result.outcome == "refused"
        else f"merge_{result.outcome}"
    )
    data = result.model_dump(mode="json")
    return enforce(announce(command, result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
