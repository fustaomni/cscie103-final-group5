# scripts/canonical_grain_run.py
"""GLD-001 is proven where the run executes (B.56, GLD-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed canonical
grain declaration the gold fact is written by. canonical-grain/v1 validates it at the boundary,
and runs.canonical_grain, the policy the merge gate asks, decides it again before the gold
merge runs. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from canonical_grain import SUBJECT, CanonicalGrain, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "canonical-grain:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CanonicalGrain, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "grain_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.56): the grain the gold fact on this target is merged at."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the grain declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "grain_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the gold fact on {target} keeps one row per canonical grain, none orphaned"
    return enforce(announce(COMMAND, decision, "grain_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
