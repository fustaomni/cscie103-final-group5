# scripts/incremental_streams_run.py
"""Seven incremental streams hold where the run executes (B.64, SLV-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declaration the run
reads; incremental-streams/v1 validates it, runs.incremental_streams decides, and a run whose
declaration breaks it, or that cannot read it, exits non-zero before it streams.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from incremental_streams import SUBJECT, IncrementalStreams, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "incremental-streams:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IncrementalStreams, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "streams_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the declaration the run reads on target, refusing what cannot be observed."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the incremental streams for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "streams_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} streams all seven sources incrementally"
    return enforce(announce(COMMAND, decision, "streams_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
