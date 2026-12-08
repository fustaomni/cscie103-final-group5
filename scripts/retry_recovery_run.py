# scripts/retry_recovery_run.py
"""Injected failures repair to a clean run where the run executes (F.61, OPS-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed recovery
record the run keeps. retry-recovery/v1 validates it at the boundary, and runs.retry_recovery,
the policy the merge gate (F.35) asks, decides it again before the run is marked done. A record
that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from retry_recovery import RECOVERY, SUBJECT, RetryRecoveryCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "retry-recovery:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RetryRecoveryCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "recovery_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.61): the recovery record the run keeps, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{RECOVERY} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "recovery_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} repairs every injected failure to a clean run"
    return enforce(announce(COMMAND, decision, "recovery_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
