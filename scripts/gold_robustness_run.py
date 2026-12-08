# scripts/gold_robustness_run.py
"""GLD-005 is proven where the run executes (B.73, GLD-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed gold replay
declaration. gold-robustness validates it at the boundary, and runs.gold_robustness decides it
again before a gold rerun or replay writes. A declaration that cannot be read refuses: nothing
unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from gold_robustness import SUBJECT, GoldRobustness, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "gold-robustness:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, GoldRobustness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "robustness_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.73): the reruns and replays of gold on this target."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the gold replay declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "robustness_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"gold on {target} gives the same rows when rerun and is unchanged when merged twice"
    return enforce(announce(COMMAND, decision, "robustness_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
