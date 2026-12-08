# scripts/contracts_gate_run.py
"""No run executes code ahead of its agreed schema (F.47, GOV-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the tree a run is about to
execute: its governed layers, read by contracts_gate.observe. contracts-gate/v1 holds them, and
runs.contracts_gate, the policy the merge gate (C.1) asks, refuses a layer whose package holds
implemented code before its schema is agreed. A tree that cannot be observed refuses: nothing
unread becomes a pass.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from contracts_gate import ENTRYPOINT, LAYERS, POLICY, SUBJECT, ContractsGate, observe
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "contracts-gate:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, SyntaxError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ContractsGate, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "contracts_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.47): the tree a run executes, judged by runs.contracts_gate."""
    try:
        observed = ContractsGate(layers=observe(root).layers)
    except UNOBSERVED as failure:
        return _unjudged(f"{LAYERS} cannot be observed for {target}: {failure}")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "contracts_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.layers)} layer(s) on {target}, no code ahead of its schema"
    return enforce(announce(COMMAND, decision, "contracts_gated", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
