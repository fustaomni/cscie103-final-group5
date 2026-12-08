# scripts/row_statuses_run.py
"""BI-002 is proven where the run executes (D.42, BI-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed row status
declaration. row-statuses validates it at the boundary, and runs.row_statuses decides it again
before report_published is written. A declaration that cannot be read refuses: nothing unread
passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from row_statuses import SUBJECT, RowStatuses, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "row-statuses:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RowStatuses, reason)
    decision = decide(rejected)
    code = "row_statuses_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.42): the row statuses this target publishes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the row status declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "row_statuses_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every row published on {target} is MATCHED, PENDING_ACTUAL or NO_FORECAST"
    return enforce(announce(COMMAND, decision, "row_statuses_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
