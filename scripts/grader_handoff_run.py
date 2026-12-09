# scripts/grader_handoff_run.py
"""REL-002 is proven where the run executes (F.70, REL-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed grader
handoff declaration the run's evidence export follows. grader-handoff/v1 validates it at the
boundary, and runs.grader_handoff, the policy the merge gate (F.42) asks, decides it again
before any evidence is handed off. A declaration that cannot be read refuses: nothing unread
passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from grader_handoff import SUBJECT, GraderHandoff, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "grader-handoff:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GraderHandoff, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "handoff_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.70): how the grader evidence is handed off on this target."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the grader handoff declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "handoff_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the grader handoff on {target} keeps every county value at the restricted level"
    return enforce(announce(COMMAND, decision, "handoff_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
