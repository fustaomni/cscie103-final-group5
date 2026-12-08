# scripts/daily_deadline_run.py
"""OPS-003 is proven where the run executes (F.59, OPS-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed deadline
beside the job the bundle deploys. daily-deadline/v1 validates it at the boundary, and
runs.daily_deadline, the policy the merge gate (F.33) asks, decides it again before the run
starts. A declaration or bundle that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from daily_deadline import SUBJECT, DailyDeadlineCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "daily-deadline:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DailyDeadlineCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "deadline_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.59): the deadline the deployed job must end by, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the deadline declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "deadline_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{observed.job} on {target} ends by its publication deadline"
    return enforce(announce(COMMAND, decision, "deadline_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
