# scripts/scoring_binding_run.py
"""ML-006 is proven where the run executes (E.23, ML-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed scoring
binding batch scoring writes forecasts by. scoring-binding/v1 validates it at the boundary, and
runs.scoring_binding, the policy the merge gate asks, decides it again before scoring runs.
A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from scoring_binding import SUBJECT, ScoringBinding, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "scoring-binding:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ScoringBinding, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "binding_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.23): the binding scoring on this target writes forecasts by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the scoring binding cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "binding_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"each forecast scored on {target} is bound to the Champion it was scored with"
    return enforce(announce(COMMAND, decision, "binding_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
