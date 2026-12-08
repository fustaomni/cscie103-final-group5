# scripts/report_snapshot_run.py
"""PUB-002 is proven where the run executes (B.58, PUB-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed report
snapshot declaration. report-snapshot validates it at the boundary, and runs.report_snapshot
decides it again before the report is published. A declaration that cannot be read refuses:
nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from report_snapshot import SUBJECT, ReportSnapshot, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "report-snapshot:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReportSnapshot, reason)
    decision = decide(rejected)
    code = "report_snapshot_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.58): the snapshot this target publishes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the report snapshot declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "report_snapshot_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the report on {target} holds one committed batch, verified before commit"
    return enforce(announce(COMMAND, decision, "report_snapshot_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
