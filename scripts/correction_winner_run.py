# scripts/correction_winner_run.py
"""SLV-005 is proven where the run executes (B.54, SLV-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed as-of winner
declaration the silver run follows. correction-winner/v2 validates it at the boundary, and
runs.correction_winner, the policy the merge gate (B.29) asks, decides it again before the run
writes. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from correction_winner import SUBJECT, CorrectionWinner, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "correction-winner:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, CorrectionWinner, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "winner_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.54): the winner rule the silver run follows, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the winner declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "winner_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the silver run on {target} keeps the highest data_block_id as the winner"
    return enforce(announce(COMMAND, decision, "winner_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
