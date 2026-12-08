# scripts/daily_completeness_run.py
"""COV-002 is proven where the run executes (B.69, COV-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed daily
completeness declaration each business date is judged by. daily-completeness/v1 validates it at
the boundary, and runs.daily_completeness, the policy the merge gate (B.35) asks, decides it
again before a date is marked. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from daily_completeness import SUBJECT, DailyCompleteness, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "daily-completeness:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DailyCompleteness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "completeness_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.69): the completeness rule each business date on this target meets."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the completeness declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "completeness_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"each business date on {target} is judged complete against the frozen profile"
    return enforce(announce(COMMAND, decision, "completeness_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
