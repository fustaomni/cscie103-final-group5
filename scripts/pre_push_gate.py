# scripts/pre_push_gate.py
"""The pre-push gate: a clean pass the ledger holds for this tree is reused (D.519).

check, then the hook, then pr's snapshot each gated the same tree. A pass belongs to the tree it
judged: when the signed ledger holds a clean pass of check or check:offline for the tree HEAD
holds now, and the checkout holds only that tree, the hook reuses it; otherwise it runs the
offline gate. CI still runs every gate from a fresh checkout.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

import pre_push_scope
from command_outcome import announce
from contract_base import Contract
from gate_reuse import passed_for_tree
from run_ledger import default_ledger, observed_tree
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "hook:gate"
SUBJECT = "pre_push_gate"
POLICY = ROOT / "policies" / "runs" / "pre_push_gate"
ENTRYPOINT = "data.runs.pre_push_gate.deny"


class GateOutcome(Contract):
    """pre-push-gate/v1: the tree, whether its recorded pass was reused, and the gate's exit."""

    CONTRACT_ID: ClassVar[str] = "pre-push-gate/v1"

    contract: Literal["pre-push-gate/v1"] = "pre-push-gate/v1"
    tree: str
    clean: bool
    reused: bool
    exit_code: int
    # F.222: true when the push only retired branches, so the offline gate was not run.
    skipped: bool = False


def _offline() -> int:
    """The offline gate, streamed as the hook ran it before (D.519)."""
    return subprocess.run(["mise", "run", "check:offline"], check=False).returncode


def main(
    argv: Sequence[str] | None = None,
    *,
    ledger: Path | None = None,
    observe: Callable[[], tuple[str, bool]] | None = None,
    run: Callable[[], int] | None = None,
    scope: Callable[[], pre_push_scope.PushScope] | None = None,
) -> int:
    """Reuse a clean pass recorded for this tree, or run the offline gate; policy decides."""
    tree, clean = (observe or observed_tree)()
    if pre_push_scope.retiring((scope or pre_push_scope.observe)()):
        print("gate (offline): skipped, the push only archives or deletes retired branches")
        outcome = GateOutcome(tree=tree, clean=clean, reused=False, exit_code=0, skipped=True)
    elif clean and passed_for_tree(tree, ledger or default_ledger()):
        print(f"gate (offline): reused the clean pass recorded for tree {tree[:12]}")
        outcome = GateOutcome(tree=tree, clean=clean, reused=True, exit_code=0)
    else:
        exited = (run or _offline)()
        outcome = GateOutcome(tree=tree, clean=clean, reused=False, exit_code=exited)
    found = evaluate(outcome, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    observed = outcome.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "gate_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    message = "reused a recorded clean pass" if outcome.reused else "the offline gate passed"
    if outcome.skipped:
        message = "the push only retires branches, so the offline gate was not run"
    return enforce(announce(COMMAND, decision, "gate_passed", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
