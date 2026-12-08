# scripts/time_identity_run.py
"""The time identity holds where the run executes (C.21, SRC-009 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is each declared
clock-change day counted by the zone database of the machine the run executes on.
time-identity/v1 validates the declaration at the boundary, and runs.time_identity, the
policy the merge gate (C.17) asks, refuses a run whose zone database disagrees with a
declared day. A declaration or zone that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from time_identity import IDENTITY, SOURCE_ZONE, SUBJECT, TimeIdentityCheck, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "time-identity:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TimeIdentityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identity_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (C.21): the declared days counted where the run executes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{IDENTITY} cannot be observed on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    held = len(observed.days)
    message = f"{held} declared day(s) keep their {SOURCE_ZONE} hours on {target}"
    return enforce(announce(COMMAND, decision, "identity_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
