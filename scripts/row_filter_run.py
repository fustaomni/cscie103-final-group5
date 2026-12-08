# scripts/row_filter_run.py
"""The county row filter keeps its approved version where the run executes (D.32, SEC-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declaration and the body
the run deploys; row-filter/v1 validates them, runs.row_filter decides, and a run whose filter
breaks it, or that cannot read it, exits non-zero before it publishes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from row_filter import SUBJECT, RowFilterCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "row-filter:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RowFilterCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "filter_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the row filter the run deploys on target, refusing what cannot be observed."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the row filter for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "filter_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} keeps the row filter's approved version on county"
    return enforce(announce(COMMAND, decision, "filter_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
