# scripts/matched_evaluation_run.py
"""ML-008 is proven where the run executes (E.26, ML-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed matched-only
evaluation declaration. matched-evaluation validates it at the boundary, and
runs.matched_evaluation decides it again before the evaluation is scored. A declaration that
cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from matched_evaluation import SUBJECT, MatchedEvaluation, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "matched-evaluation:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MatchedEvaluation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evaluation_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.26): the evaluation this target scores."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the evaluation declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evaluation_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the evaluation on {target} scores matched pairs only, one actual per prediction"
    return enforce(announce(COMMAND, decision, "evaluation_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
