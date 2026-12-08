# scripts/dashboard_datasets_run.py
"""BI-001 is proven where the run executes (D.35, BI-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed dashboard
dataset declaration. dashboard-datasets/v1 validates it at the boundary, and
runs.dashboard_datasets decides it again before the run refreshes the dashboard. A declaration
that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from dashboard_datasets import SUBJECT, DashboardDatasets, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "dashboard-datasets:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DashboardDatasets, reason)
    decision = decide(rejected)
    code = "dashboard_datasets_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.35): the dataset rule this target refreshes the dashboard under."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the dashboard dataset declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dashboard_datasets_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} refreshes six charts read only from report_published"
    return enforce(announce(COMMAND, decision, "dashboard_datasets_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
