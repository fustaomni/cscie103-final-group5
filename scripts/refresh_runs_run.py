# scripts/refresh_runs_run.py
"""BI-004 is proven where the run executes (D.44, BI-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed refresh
declaration the daily job's dashboard task follows. refresh-runs/v1 validates it at the
boundary, and runs.refresh_runs, the policy the merge gate (D.28) asks, decides it again
before the run reports. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from refresh_runs import SUBJECT, RefreshRuns, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "refresh-runs:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RefreshRuns, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "refresh_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.44): the refresh the daily job's dashboard task follows, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the refresh declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "refresh_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} refreshes the dashboard last, on its periodic trigger"
    return enforce(announce(COMMAND, decision, "refresh_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
