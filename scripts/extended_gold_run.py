# scripts/extended_gold_run.py
"""GLD-004 is proven where the run executes (B.72, GLD-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed extended
gold energy-price declaration. extended-gold validates it at the boundary, and runs.extended_gold
decides it again before the extended gold product is written. A declaration that cannot be read
refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from extended_gold import SUBJECT, ExtendedGold, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "extended-gold:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ExtendedGold, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "extended_gold_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.72): the extended gold product this target writes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the extended gold declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "extended_gold_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the extended gold product on {target} holds its declared table and grain"
    return enforce(announce(COMMAND, decision, "extended_gold_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
