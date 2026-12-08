# scripts/staging_validation_run.py
"""PUB-003 is proven where the run executes (B.74, PUB-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed staging
validation declaration. staging-validation validates it at the boundary, and
runs.staging_validation decides it again before a staged attempt is published. A declaration
that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from staging_validation import SUBJECT, StagingValidation, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "staging-validation:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StagingValidation, reason)
    decision = decide(rejected)
    code = "staging_validation_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.74): the staging rule this target publishes under."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the staging validation declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "staging_validation_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} publishes a staged attempt only when every verdict holds"
    return enforce(announce(COMMAND, decision, "staging_validation_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
