# scripts/pr_merge.py
"""pr:merge <number> -- verify and merge an existing pull request by number (D.352).

Ported from cs1090a-recsys's pr:merge (RS.22): for Dependabot updates and branches opened on
another machine, the same checks-verified merge as pr, with nothing checked out or pushed.

THE MERGE IS THE HUB'S OWN. pr's merge_when_green is entered by number, so the pull request
waits for its checks, is judged by readiness, and goes through the merge queue like any other;
recsys's direct merge endpoint is not ported. runs.pr_merge judges three times: the argument
before GitHub is asked anything, the base once the pull request is read (develop only, an
unread base included), and the state read back after the merge (MERGED, or refused).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from pr import (
    ChecksPendingError,
    MergeResult,
    PullRequest,
    merge_when_green,
    pending_outcome,
    pr_state,
)
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "pr_merge"
POLICY = ROOT / "policies" / "runs" / "pr_merge"
ENTRYPOINT = "data.runs.pr_merge.deny"

Observe = Callable[[int], PullRequest]
Merge = Callable[[int], MergeResult | None]


class PrMergeRequest(Contract):
    """pr-merge-request/v1: the argument given, and the pull request as GitHub reported it."""

    contract: Literal["pr-merge-request/v1"] = "pr-merge-request/v1"
    arguments: tuple[str, ...]
    number: int | None = None
    base: str | None = None
    state: str | None = None
    state_after: str | None = None


class MergeOutcome(Contract):
    outcome: Literal["merged", "refused"]
    message: str
    request: PrMergeRequest
    decision: Decision


def _number(arguments: Sequence[str]) -> int | None:
    """The single positive pull request number given, or None."""
    if len(arguments) != 1:
        return None
    given = arguments[0]
    if not (given.isascii() and given.isdigit()) or int(given) < 1:
        return None
    return int(given)


def _judged(request: PrMergeRequest) -> tuple[Decision, MergeOutcome | None]:
    """The decision on what is known so far, and the refusal it makes, if any."""
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action == "proceed":
        return decision, None
    refusal = MergeOutcome(
        outcome="refused", message=reasons(found), request=request, decision=decision
    )
    return decision, refusal


def merge_existing(
    argv: Sequence[str], *, observe: Observe = pr_state, merge: Merge = merge_when_green
) -> MergeOutcome:
    """Judged before GitHub is asked, again on the pull request read, again once merged."""
    request = PrMergeRequest(arguments=tuple(argv), number=_number(argv))
    decision, refusal = _judged(request)
    if refusal is not None:
        return refusal
    number = request.number
    if number is None:
        raise ValueError("runs.pr_merge let a request with no pull request number through")
    observed = observe(number)
    request = request.model_copy(update={"base": observed.base, "state": observed.state})
    decision, refusal = _judged(request)
    if refusal is not None:
        return refusal
    result = merge(number)
    after = observe(number)
    request = request.model_copy(update={"state_after": after.state})
    decision, refusal = _judged(request)
    if refusal is not None:
        return refusal
    landed = f" as {result.sha[:12]}" if result is not None else ""
    message = f"PR #{number} merged into develop{landed}; next: mise run sync"
    return MergeOutcome(outcome="merged", message=message, request=request, decision=decision)


def main(argv: Sequence[str] | None = None) -> int:
    """pr:merge <number>: a pull request merged by number, or refused with the reason."""
    # A GATE STILL RUNNING AT THE CEILING ENDS PENDING, NEVER FAILED (D.364).
    try:
        result = merge_existing(list(sys.argv[1:] if argv is None else argv))
    except ChecksPendingError as pending:
        held = pending_outcome("pr:merge", pending)
        print(held.model_dump_json(indent=2))
        return held.exit_code
    if result.outcome == "refused":
        code = refusal_code(result.decision, "pr_merge_refused")
    else:
        code = "pr_merged"
    data = result.model_dump(mode="json")
    return enforce(announce("pr:merge", result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
