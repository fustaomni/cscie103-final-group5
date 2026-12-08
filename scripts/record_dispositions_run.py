# scripts/record_dispositions_run.py
"""One current disposition per record holds where the run executes (B.53, SLV-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed disposition
declaration the dispositions task follows. record-dispositions/v1 validates it at the boundary,
and runs.record_dispositions, the policy the merge gate (B.27) asks, decides it again before
gold is merged. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from record_dispositions import SUBJECT, RecordDispositions, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "record-dispositions:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecordDispositions, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "dispositions_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.53): the dispositions declaration, judged before gold merges."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the dispositions declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dispositions_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every bronze record on {target} has one current disposition, counts conserved"
    return enforce(announce(COMMAND, decision, "dispositions_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
