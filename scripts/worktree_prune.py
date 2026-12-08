# scripts/worktree_prune.py
"""worktree:prune [--yes] removes registrations whose directories are gone (D.506).

D.442 made every observer report a worktree git marks prunable, and kept pruning a separate,
explicit step: an observer that prunes can drop a live worktree's entry. This is that step,
built as branches:prune is (D.11). The model proposes only what git marks prunable and not
locked, runs.worktree_prune refuses any other proposal, and git worktree prune itself never
removes a locked entry. A DRY RUN UNLESS --yes: without it the plan is reported and nothing
changes; with it the registrations are observed afresh, so what is pruned is what was judged.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict
from worktree import parse_worktrees

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "worktree:prune"
SUBJECT = "worktree_prune"
POLICY = ROOT / "policies" / "runs" / "worktree_prune"
ENTRYPOINT = "data.runs.worktree_prune.deny"
USAGE = "usage: mise run run worktree:prune [--yes]"


class Registration(Contract):
    """One worktree git registers: its path, and git's own prunable and locked markers."""

    path: str
    prunable: bool
    locked: bool


class Inventory(Contract):
    """Every worktree git registers."""

    worktrees: tuple[Registration, ...]


class PruneRequest(Contract):
    """worktree-prune-request/v1: what worktree:prune proposes, judged by runs.worktree_prune."""

    CONTRACT_ID: ClassVar[str] = "worktree-prune-request/v1"

    contract: Literal["worktree-prune-request/v1"] = "worktree-prune-request/v1"
    candidates: tuple[Registration, ...]
    execute: bool


def registrations() -> Inventory:
    """Every worktree git registers, with git's own prunable and locked markers (D.442)."""
    return Inventory(
        worktrees=tuple(
            Registration(
                path=entry["worktree"],
                prunable="prunable" in entry,
                locked="locked" in entry,
            )
            for entry in parse_worktrees()
        )
    )


def prune_registrations() -> bool:
    """git worktree prune, which removes only registrations git marks prunable and not locked."""
    return git("worktree", "prune", cwd=ROOT).returncode == 0


def main(
    argv: Sequence[str] | None = None,
    *,
    observe: Callable[[], Inventory] | None = None,
    prune: Callable[[], bool] | None = None,
) -> int:
    """worktree:prune [--yes] -- observe, propose, judge, then report or prune."""
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg != "--yes" for arg in args):
        rejected = schema_verdict(SUBJECT, PruneRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    execute = "--yes" in args
    try:
        inventory = (observe or registrations)()
    except SystemExit as unreadable:
        reason = f"the worktrees could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    candidates = tuple(
        entry for entry in inventory.worktrees if entry.prunable and not entry.locked
    )
    request = PruneRequest(candidates=candidates, execute=execute)
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "prune_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    named = ", ".join(entry.path for entry in candidates) or "nothing"
    if not execute:
        message = f"would prune {named}; run with --yes to prune"
        return enforce(announce(COMMAND, decision, "prune_planned", message, observed))
    if candidates and not (prune or prune_registrations)():
        reason = f"git worktree prune failed, so {named} may still be registered"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "prune_incomplete", reason, observed))
    return enforce(announce(COMMAND, decision, "pruned", f"pruned {named}", observed))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
