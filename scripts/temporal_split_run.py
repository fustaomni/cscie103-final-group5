# scripts/temporal_split_run.py
"""The temporal split and baseline hold where the run executes (E.20, ML-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed split
declaration the training run reads. temporal-split/v1 validates it at the boundary, and
runs.temporal_split, the policy the merge gate (E.13) asks, decides it again before the run
trains. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from temporal_split import DECLARATION, SUBJECT, TemporalSplit, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "temporal-split:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TemporalSplit, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "split_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.20): the split the run trains on, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DECLARATION} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "split_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} splits by time, never shuffled, and selects on validation"
    return enforce(announce(COMMAND, decision, "split_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
