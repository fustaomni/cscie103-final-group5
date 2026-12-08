# scripts/trigger_timing_run.py
"""The job's trigger timing holds where the run executes (F.56, OPS-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed timing and
the job the run deploys. trigger-timing/v1 validates both at the boundary, and
runs.trigger_timing, the policy the merge gate (F.28) asks, decides them again before the job
runs. Anything that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from trigger_timing import JOB, SUBJECT, TIMING, TriggerTimingCheck, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "trigger-timing:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TriggerTimingCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "timing_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.56): the job the run deploys, judged against its declared timing."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{TIMING} or {JOB} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "timing_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the job on {target} runs at its declared time, zone and concurrency"
    return enforce(announce(COMMAND, decision, "timing_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
