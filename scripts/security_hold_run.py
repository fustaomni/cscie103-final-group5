# scripts/security_hold_run.py
"""SEC-006 is proven where the run executes (D.37, SEC-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed security
hold declaration the run's recovery states follow. security-hold/v1 validates it at the
boundary, and runs.security_hold, the policy the merge gate (D.21) asks, decides it again
before the run reports. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from security_hold import SUBJECT, SecurityHold, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "security-hold:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SecurityHold, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "hold_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.37): the security hold the run's recovery follows, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the security hold declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "hold_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} restores a held batch only through the logged recovery states"
    return enforce(announce(COMMAND, decision, "hold_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
