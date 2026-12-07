# scripts/deps_merge.py
"""deps:merge -- merge every open dependency update whose checks are green (D.349).

Ported from cs1090a-recsys's deps:merge (RS.10). Four updates once sat open for eight days with
every check green because nothing looked; this looks. Each one goes through pr:merge, so it is
judged by readiness and merged by the merge queue like any other pull request.

ONE THAT IS NOT READY IS LEFT OPEN, NOT FAILED. pr:merge returns its own refusals, and pr's wait
still exits on a red check, a timeout or a standing poll failure; either leaves that update open
with its reason, and the sweep goes on. THE SCOPE IS DEPENDABOT'S, declared in dependabot.yml.
A LIST THAT COULD NOT BE READ IS REFUSED, never reported as nothing open.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from pr import ChecksPendingError
from pr_merge import merge_existing
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "deps_merge"
POLICY = ROOT / "policies" / "runs" / "deps_merge"
ENTRYPOINT = "data.runs.deps_merge.deny"
DEPENDENCY_AUTHOR = "app/dependabot"
LIST_FIELDS = "number,title,headRefName,author"
LIMIT = 100


class _Author(Reading):
    login: str = ""


class Update(Reading):
    """One open pull request as gh lists it."""

    number: int = Field(gt=0)
    title: str = ""
    branch: str = Field(default="", alias="headRefName")
    author: _Author = Field(default_factory=_Author)


_LISTING: TypeAdapter[tuple[Update, ...]] = TypeAdapter(tuple[Update, ...])

Observe = Callable[[], tuple[Update, ...] | None]
Merge = Callable[[int], str | None]


class LeftOpen(Contract):
    number: int
    reason: str


class DepsMergeSweep(Contract):
    """deps-merge-sweep/v1: what was listed, what merged, and what was left open and why."""

    contract: Literal["deps-merge-sweep/v1"] = "deps-merge-sweep/v1"
    listed: bool
    updates: tuple[int, ...] = ()
    merged: tuple[int, ...] = ()
    left: tuple[LeftOpen, ...] = ()


class SweepOutcome(Contract):
    outcome: Literal["swept", "refused"]
    message: str
    evidence: DepsMergeSweep
    decision: Decision


def _ours(listed: Sequence[Update]) -> tuple[Update, ...]:
    ours = [update for update in listed if update.author.login == DEPENDENCY_AUTHOR]
    return tuple(sorted(ours, key=lambda update: update.number))


def updates_from(payload: Sequence[object]) -> tuple[Update, ...]:
    """The open Dependabot updates in a gh pr list reply, by number."""
    return _ours([Update.model_validate(entry) for entry in payload])


def observe_updates() -> tuple[Update, ...] | None:
    """The open Dependabot updates, or None when gh could not list them."""
    result = subprocess.run(
        ["gh", "pr", "list", "--state", "open", "--limit", str(LIMIT), "--json", LIST_FIELDS],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if result.returncode != 0:
        return None
    try:
        return _ours(_LISTING.validate_json(result.stdout))
    except ValidationError:
        return None


def _merge_by_number(number: int) -> str | None:
    """pr:merge for one update: None once merged, otherwise the refusal's reason."""
    result = merge_existing([str(number)])
    return None if result.outcome == "merged" else result.message


def sweep(updates: Sequence[Update], merge: Merge) -> tuple[tuple[int, ...], tuple[LeftOpen, ...]]:
    """Merge each update; one refused, by return or by exit, is left open and the rest go on."""
    merged: list[int] = []
    left: list[LeftOpen] = []
    for update in updates:
        print(f"\n--- #{update.number} {update.title[:70]}")
        try:
            refusal = merge(update.number)
        except SystemExit as stopped:
            refusal = str(stopped)
        except ChecksPendingError as pending:
            # D.364: a gate still running at pr's ceiling is pending, not failed. That update is
            # left open, saying so, and the sweep goes on to the rest.
            refusal = f"pending: {pending}"
        if refusal is None:
            merged.append(update.number)
        else:
            print(f"left open: {refusal}")
            left.append(LeftOpen(number=update.number, reason=refusal))
    return tuple(merged), tuple(left)


def _judged(evidence: DepsMergeSweep) -> tuple[Decision, str]:
    found = evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _summary(evidence: DepsMergeSweep) -> str:
    if not evidence.updates:
        return "no dependency updates are open"
    merged = ", ".join(f"#{number}" for number in evidence.merged) or "none"
    left = ", ".join(f"#{item.number}" for item in evidence.left) or "none"
    counted = f"merged {len(evidence.merged)} of {len(evidence.updates)}: {merged}"
    return f"{counted}; left open for the next sweep: {left}"


def merge_dependency_updates(
    *, observe: Observe = observe_updates, merge: Merge = _merge_by_number
) -> SweepOutcome:
    """List the open updates, sweep them, and judge what happened to every one."""
    updates = observe()
    if updates is None:
        evidence = DepsMergeSweep(listed=False)
    else:
        merged, left = sweep(updates, merge)
        numbers = tuple(update.number for update in updates)
        evidence = DepsMergeSweep(listed=True, updates=numbers, merged=merged, left=left)
    decision, why = _judged(evidence)
    if decision.action != "proceed":
        return SweepOutcome(outcome="refused", message=why, evidence=evidence, decision=decision)
    return SweepOutcome(
        outcome="swept", message=_summary(evidence), evidence=evidence, decision=decision
    )


def main() -> int:
    """deps:merge: every open dependency update merged, or left open with its reason."""
    result = merge_dependency_updates()
    if result.outcome == "refused":
        code = refusal_code(result.decision, "deps_merge_refused")
    else:
        code = "deps_swept"
    data = result.model_dump(mode="json")
    return enforce(announce("deps:merge", result.decision, code, result.message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
