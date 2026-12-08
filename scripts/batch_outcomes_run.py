# scripts/batch_outcomes_run.py
"""REL-001 is proven where the run executes (F.69, REL-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed batch outcomes
declaration the daily job reports by. batch-outcomes/v1 validates it at the boundary, and
runs.batch_outcomes, the policy the merge gate (F.41) asks, decides it again before the run
reports. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from batch_outcomes import SUBJECT, BatchOutcomes, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "batch-outcomes:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BatchOutcomes, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "outcomes_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.69): the outcomes the daily job reports, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the outcomes declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "outcomes_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} reports six separate outcomes"
    return enforce(announce(COMMAND, decision, "outcomes_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
