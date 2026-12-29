# scripts/worktree_request.py
"""worktree_request -- each worktree request is typed and judged before git runs (D.135).

worktree-request/v1 records who asked, for which slug and branch, and the planned steps that
branch serves; policies/runs/worktree_request decides, and worktree.cmd_add enforces the
decision before any git call, so a refused request leaves no directory, branch or
registration (C39).
"""

from __future__ import annotations

import getpass
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from contract_base import Contract, from_document
from gitenv import git
from plan_files import branch_steps, load
from plan_models import PathEvidence, ProjectPlan, ProofEvidence
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "worktree_request"
POLICY = ROOT / "policies" / "runs" / "worktree_request"
ENTRYPOINT = "data.runs.worktree_request.deny"
# THE PLAN A REQUEST IS JUDGED AGAINST (F.281): develop as origin holds it, read at this ref.
DEVELOP = "refs/remotes/origin/develop"


class WorktreeRequest(Contract):
    """worktree-request/v1: a worktree asked for, by whom, and for which planned steps."""

    CONTRACT_ID: ClassVar[str] = "worktree-request/v1"

    contract: Literal["worktree-request/v1"] = "worktree-request/v1"
    slug: str = Field(min_length=1)
    branch: str = Field(min_length=1)
    principal: str = Field(min_length=1)
    purpose: tuple[str, ...]
    # Steps on the branch whose every inspectable evidence already holds here (D.601).
    done: tuple[str, ...] = ()


def _holds(item: PathEvidence | ProofEvidence, root: Path) -> bool:
    """A file exists here, or a named test is defined in its file here."""
    if isinstance(item, PathEvidence):
        return (root / item.path).exists()
    path, name = item.test.split("::")
    test = root / path
    return test.is_file() and f"def {name}(" in test.read_text(encoding="utf-8")


def done_steps(branch: str, root: Path = ROOT) -> tuple[str, ...]:
    """Each step on `branch` whose inspectable evidence all holds here (D.601).

    Only a file and a named test can be seen here; a step with neither is never judged done,
    so the rule can refuse a worktree nobody needs but never one a step still needs.
    """
    plan, _, _ = load(root)
    found: list[str] = []
    for step in plan.steps:
        if step.branch != branch:
            continue
        checked = [
            _holds(item, root)
            for item in step.done_when
            if isinstance(item, PathEvidence | ProofEvidence)
        ]
        if checked and all(checked):
            found.append(step.id)
    return tuple(found)


def planned_steps(spec: Path, branch: str) -> tuple[str, ...]:
    """The steps a plan:add spec plans on `branch`, read through its own contract (F.279, D.727)."""
    from plan_edit import AddSpec

    added = from_document(AddSpec, tomllib.loads(spec.read_text(encoding="utf-8")))
    return tuple(str(step["id"]) for step in added.steps if step.get("branch") == branch)


def develop_steps(branch: str, root: Path = ROOT) -> tuple[str, ...] | None:
    """F.281: every step origin/develop's plan builds on `branch`, read at that ref; None unread.

    A checkout's own plan files can predate a merge develop already holds, so the plan is read as
    git holds it at refs/remotes/origin/develop, parsed into the one plan contract (F.152).
    """
    shown = git("show", "--end-of-options", f"{DEVELOP}:context/plan.toml", cwd=root)
    if shown.returncode != 0:
        return None
    plan = from_document(ProjectPlan, tomllib.loads(shown.stdout))
    return tuple(step.id for step in plan.steps if step.branch == branch)


def observe(
    slug: str,
    *,
    principal: str | None = None,
    root: Path = ROOT,
    planned: tuple[str, ...] = (),
    develop: tuple[str, ...] = (),
) -> WorktreeRequest:
    """The request as asked: its branch, who asked, and every planned step built on it.

    PLANNED WITH THE WORKTREE (F.279, D.727): the steps a worktree:add --plan spec plans on the
    branch serve it too, so a step is planned in the new worktree, never in the checkout cutting it.
    """
    branch = f"feature/{slug}"
    return WorktreeRequest(
        slug=slug,
        branch=branch,
        principal=principal or getpass.getuser(),
        purpose=tuple(dict.fromkeys((*branch_steps(branch, root), *develop, *planned))),
        done=done_steps(branch, root),
    )


def verdict(request: WorktreeRequest) -> tuple[Decision, str]:
    """runs.worktree_request's decision on a request, and its reasons in words."""
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def judge(request: WorktreeRequest) -> Decision:
    """runs.worktree_request's decision on a request."""
    return verdict(request)[0]
