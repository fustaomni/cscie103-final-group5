# scripts/report_grain_run.py
"""PUB-001 is proven where the run executes (B.57, PUB-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed reporting
grain declaration. report-grain validates it at the boundary, and runs.report_grain decides it
again before the report is published. A declaration that cannot be read refuses: nothing unread
passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from report_grain import SUBJECT, ReportGrain, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "report-grain:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReportGrain, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "report_grain_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.57): the reporting grain this target publishes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the report grain declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "report_grain_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the report on {target} keeps every actual and every forecast at its grain"
    return enforce(announce(COMMAND, decision, "report_grain_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
