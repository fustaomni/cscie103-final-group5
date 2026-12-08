# scripts/integration_deadline_run.py
"""INT-009 is proven where the run executes (F.58, INT-009 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed integration
deadline declaration. integration-deadline validates it at the boundary, and
runs.integration_deadline decides it again before a run takes an artifact. A declaration that
cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from integration_deadline import SUBJECT, IntegrationDeadline, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "integration-deadline:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IntegrationDeadline, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "deadline_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.58): which artifacts a run on this target may take, and when."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the deadline declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "deadline_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"a run on {target} takes only artifacts from before it started; late ones wait"
    return enforce(announce(COMMAND, decision, "deadline_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
