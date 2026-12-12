# scripts/regional_matrix_run.py
"""Each county-scoped reader keeps exactly its rows where the run executes (D.33, SEC-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the regional matrix the run
reads; regional-matrix/v1 validates it, runs.regional_matrix decides, and a run whose matrix
breaks it, or that cannot read it, exits non-zero before any reader is served.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from regional_matrix import SUBJECT, RegionalMatrix, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "regional-matrix:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RegionalMatrix, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "matrix_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the regional matrix the run reads on target, refusing what cannot be observed."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the regional matrix for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "matrix_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} serves every required case with its declared rows"
    return enforce(announce(COMMAND, decision, "matrix_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
