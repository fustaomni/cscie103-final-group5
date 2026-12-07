# scripts/rollback_distinction_run.py
"""OPS-009 is proven where the run executes (F.68, OPS-009 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed declaration
of how code, data and model rollbacks are performed. rollback-distinction/v1 validates it at the
boundary, and runs.rollback_distinction, the policy the merge gate (F.40) asks, decides it again
before a rollback runs. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from rollback_distinction import SUBJECT, RollbackDistinction, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "rollback-distinction:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RollbackDistinction, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rollbacks_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.68): the rollback a run on this target may perform, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the rollback declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rollbacks_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"code, data and model rollbacks on {target} are kept apart"
    return enforce(announce(COMMAND, decision, "rollbacks_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
