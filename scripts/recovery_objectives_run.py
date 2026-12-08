# scripts/recovery_objectives_run.py
"""OPS-008 is proven where the run executes (F.67, OPS-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed recovery
objectives a recovery run is held to. recovery-objectives/v1 validates them at the boundary, and
runs.recovery_objectives, the policy the merge gate (F.39) asks, decides them again before a
recovery is labelled. Objectives that cannot be read refuse: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from recovery_objectives import SUBJECT, RecoveryObjectivesCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "recovery-objectives:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecoveryObjectivesCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "objectives_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.67): the RPO, RTO and steps a recovery on this target keeps."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the recovery objectives cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "objectives_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"a recovery on {target} meets its RPO and RTO with every step timed"
    return enforce(announce(COMMAND, decision, "objectives_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
