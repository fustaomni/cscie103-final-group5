# scripts/worktree_request.py
"""worktree_request -- each worktree request is typed and judged before git runs (D.135).

worktree-request/v1 records who asked, for which slug and branch, and the planned steps that
branch serves; policies/runs/worktree_request decides, and worktree.cmd_add enforces the
decision before any git call, so a refused request leaves no directory, branch or
registration (C39).
"""

from __future__ import annotations

import getpass
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from contract_base import Contract
from plan_files import branch_steps, load
from plan_models import PathEvidence, ProofEvidence
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "worktree_request"
POLICY = ROOT / "policies" / "runs" / "worktree_request"
ENTRYPOINT = "data.runs.worktree_request.deny"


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


def observe(slug: str, *, principal: str | None = None, root: Path = ROOT) -> WorktreeRequest:
    """The request as asked: its branch, who asked, and every planned step built on it."""
    branch = f"feature/{slug}"
    return WorktreeRequest(
        slug=slug,
        branch=branch,
        principal=principal or getpass.getuser(),
        purpose=branch_steps(branch, root),
        done=done_steps(branch, root),
    )


def verdict(request: WorktreeRequest) -> tuple[Decision, str]:
    """runs.worktree_request's decision on a request, and its reasons in words."""
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def judge(request: WorktreeRequest) -> Decision:
    """runs.worktree_request's decision on a request."""
    return verdict(request)[0]
