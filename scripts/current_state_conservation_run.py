# scripts/current_state_conservation_run.py
"""SLV-008 is proven where the run executes (B.66, SLV-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed conservation
declaration the silver run follows. current-state-conservation/v1 validates it at the boundary,
and runs.current_state_conservation, the policy the merge gate (B.31) asks, decides it again
before the run writes. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from current_state_conservation import SUBJECT, CurrentStateConservation, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "current-state-conservation:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CurrentStateConservation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "conservation_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.66): the conservation rule the silver run follows, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the conservation declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "conservation_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the silver run on {target} conserves every source_record_id"
    return enforce(announce(COMMAND, decision, "conservation_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
