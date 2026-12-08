# scripts/model_promotion_run.py
"""ML-005 is proven where the run executes (E.22, ML-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed promotion
rule a challenger model is judged by. model-promotion/v1 validates it at the boundary, and
runs.model_promotion, the policy the merge gate asks, decides it again before an alias moves.
A rule that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from model_promotion import SUBJECT, ModelPromotion, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "model-promotion:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelPromotion, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "promotion_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.22): the rule a promotion on this target is decided by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the promotion rule cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "promotion_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"a promotion on {target} is judged on validation, by its margin, and logged"
    return enforce(announce(COMMAND, decision, "promotion_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
