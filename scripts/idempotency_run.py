# scripts/idempotency_run.py
"""A second run changes nothing, checked where the run executes (F.54, INT-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the two-run records the
run leaves. run-records/v1 validates them at the boundary, and runs.idempotency, the policy the
merge gate (F.106) asks, decides every pair again before the run is marked done. Records that
cannot be read refuse: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import CommandOutcome, announce
from idempotency import RECORDS, SUBJECT, RunRecords, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "idempotency:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunRecords, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "records_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.54): every two-run record the run leaves, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{RECORDS} cannot be read on {target}: {failure}")
    # NOTHING OBSERVED IS NOTHING HELD (F.145): records that hold no pair prove no second run.
    if not observed.pairs:
        return _unjudged(f"{RECORDS} holds no two-run record on {target}: nothing was checked")
    for pair in observed.pairs:
        decision, why = judge(pair)
        if decision.action != "proceed":
            code = refusal_code(decision, "second_run_refused")
            return enforce(announce(COMMAND, decision, code, why, {}))
    said = f"the run on {target} left {len(observed.pairs)} two-run record(s), none changed"
    kept = CommandOutcome.model_validate(
        {
            "command": COMMAND,
            "outcome": "success",
            "code": "second_run_held",
            "message": said,
            "data": {},
        }
    )
    print(kept.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
