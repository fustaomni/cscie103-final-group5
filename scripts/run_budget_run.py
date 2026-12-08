# scripts/run_budget_run.py
"""The run's budget, retries and alerts hold where the run executes (F.57, OPS-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed budget and
every job the run deploys. run-budget-check/v1 validates both at the boundary, and
runs.run_budget, the policy the merge gate (F.29) asks, decides them again before the job runs.
Anything that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from run_budget import BUDGET, JOB, SUBJECT, RunBudgetCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run-budget:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunBudgetCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "budget_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.57): every job the run deploys, judged against its budget."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{BUDGET} or {JOB} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "budget_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every job on {target} keeps its declared budget, retries and alert paths"
    return enforce(announce(COMMAND, decision, "budget_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
