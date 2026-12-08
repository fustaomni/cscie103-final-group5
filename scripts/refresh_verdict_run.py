# scripts/refresh_verdict_run.py
"""BI-006 is proven where the run executes (D.46, BI-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed declaration
of how each refresh cycle is judged: DAILY_REFRESH and RECOVERY, never folded. refresh-verdict/v1
validates it at the boundary, and runs.refresh_verdict, the policy the merge gate (D.30) asks,
decides it again before the run reports. A declaration that cannot be read refuses: nothing
unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from refresh_verdict import SUBJECT, RefreshVerdict, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "refresh-verdict:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RefreshVerdict, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "refresh_verdict_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.46): the daily refresh and recovery verdicts, judged apart."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the refresh verdict declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "refresh_verdict_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} judges daily refresh and recovery apart"
    return enforce(announce(COMMAND, decision, "refresh_verdict_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
