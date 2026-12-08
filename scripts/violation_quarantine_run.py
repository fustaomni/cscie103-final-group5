# scripts/violation_quarantine_run.py
"""The violation quarantine holds where the run executes (B.52, SLV-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed quarantine
declaration the silver run reads. violation-quarantine/v1 validates it at the boundary, and
runs.violation_quarantine, the policy the merge gate (B.26) asks, decides it again before the
run writes a violation row. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from violation_quarantine import DECLARATION, SUBJECT, ViolationQuarantine, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "violation-quarantine:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ViolationQuarantine, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "quarantine_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.52): the quarantine the run writes by, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DECLARATION} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "quarantine_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} writes one keyed violation row and a replay changes nothing"
    return enforce(announce(COMMAND, decision, "quarantine_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
