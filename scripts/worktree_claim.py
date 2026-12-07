# scripts/worktree_claim.py
"""worktree_claim -- a refused claim says why, from both of git's streams (D.543).

git runs the pre-push hook with the hook's stdout kept apart from its own stderr, so a hook's
reason reaches the claim only on stdout. claim-refusal/v1 records the push's exit, both streams
and each job lefthook's summary marks failed; policies/runs/worktree_claim decides, and
worktree.claim enforces it where the push returns.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "worktree_claim"
POLICY = ROOT / "policies" / "runs" / "worktree_claim"
ENTRYPOINT = "data.runs.worktree_claim.deny"
SUMMARY = "summary:"
FAILED = "\U0001f94a "
TIMING = re.compile(r"\s*\([0-9.]+ seconds?\)$")
TAIL = 20


class ClaimRefusal(Contract):
    """claim-refusal/v1: a refused claim push, as git and its pre-push hook reported it."""

    CONTRACT_ID: ClassVar[str] = "claim-refusal/v1"

    contract: Literal["claim-refusal/v1"] = "claim-refusal/v1"
    branch: str
    exit_code: int
    stdout: str
    stderr: str
    failed_jobs: tuple[str, ...]


def failed_jobs(stdout: str) -> tuple[str, ...]:
    """Each job lefthook's summary marks failed; its header box, before summary:, never counts."""
    jobs: list[str] = []
    summarised = False
    for line in stdout.splitlines():
        text = line.strip()
        if text.startswith(SUMMARY):
            summarised = True
        elif summarised and text.startswith(FAILED):
            jobs.append(TIMING.sub("", text.removeprefix(FAILED)).strip())
    return tuple(jobs)


def observe(branch: str, exit_code: int, stdout: str, stderr: str) -> ClaimRefusal:
    """A refused claim push, as git and its pre-push hook reported it."""
    return ClaimRefusal(
        branch=branch,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        failed_jobs=failed_jobs(stdout),
    )


def verdict(refusal: ClaimRefusal) -> tuple[Decision, str]:
    """runs.worktree_claim's decision on a refused claim, and its reasons in words."""
    found = evaluate(refusal, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def judge(refusal: ClaimRefusal) -> Decision:
    """runs.worktree_claim's decision on a refused claim."""
    return verdict(refusal)[0]


def explained(refusal: ClaimRefusal) -> str:
    """What the claim adds to its refusal: the policy's reasons and the hook's last words."""
    _, said = verdict(refusal)
    lines = [line.strip() for line in refusal.stdout.splitlines() if line.strip()]
    tail = " / ".join(lines[-TAIL:])
    return f"; {said}" + (f"; the hook said: {tail}" if tail else "")
