# scripts/numbered_materialization_run.py
"""Numbered materialization holds where the run executes (B.49, ING-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declaration the run
reads; numbered-materialization/v1 validates it, runs.numbered_materialization decides, and a run
whose declaration breaks it, or that cannot read it, exits non-zero before it materializes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from numbered_materialization import SUBJECT, NumberedMaterialization, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "numbered-materialization:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, NumberedMaterialization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "payload_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the declaration the run reads on target, refusing what cannot be observed."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the materialization for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "payload_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} materializes each payload once and never overwrites it"
    return enforce(announce(COMMAND, decision, "payload_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
