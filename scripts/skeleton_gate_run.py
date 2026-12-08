# scripts/skeleton_gate_run.py
"""The walking skeleton's nine checks hold where the run executes (F.50, INT-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed gate,
skeleton and registry the run reads. skeleton-gate/v1 validates them at the boundary, and
runs.skeleton_gate, the policy the merge gate (F.21) asks, decides them again before the run
proceeds. A skeleton that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from skeleton_gate import GATE, ORDER, SKELETON, SUBJECT, SkeletonGate, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "walking-skeleton:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SkeletonGate, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "skeleton_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.50): the skeleton the run reads, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{GATE}, {SKELETON} or {ORDER} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "skeleton_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} holds {len(observed.checks)} governed, registered check(s)"
    return enforce(announce(COMMAND, decision, "skeleton_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
