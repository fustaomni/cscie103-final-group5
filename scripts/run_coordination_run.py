# scripts/run_coordination_run.py
"""INT-008 is proven where the run executes (F.60, INT-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed coordination
declaration every job shares the quota by. run-coordination/v1 validates it at the boundary, and
runs.run_coordination, the policy the merge gate (F.34) asks, decides it again before the run
starts. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from run_coordination import SUBJECT, RunCoordination, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run-coordination:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunCoordination, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coordination_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.60): the quota coordination the run starts under, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the coordination declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coordination_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every job on {target} shares the quota by the declared coordination"
    return enforce(announce(COMMAND, decision, "coordination_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
