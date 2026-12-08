# scripts/merge_correctness_run.py
"""GLD-002 is proven where the run executes (B.70, GLD-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed set-based
MERGE declaration the gold fact is reconciled by. merge-correctness/v1 validates it at the
boundary, and runs.merge_correctness, the policy the merge gate asks, decides it again before the
gold merge runs. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from merge_correctness import SUBJECT, MergeCorrectness, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "merge-correctness:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MergeCorrectness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "merge_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.70): the MERGE the gold fact on this target is reconciled by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the merge declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "merge_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the gold fact on {target} is reconciled by one set-based MERGE over the snapshot"
    return enforce(announce(COMMAND, decision, "merge_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
