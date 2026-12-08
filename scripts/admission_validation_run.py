# scripts/admission_validation_run.py
"""A file is validated before it is admitted, where the run executes (B.48, ING-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed validation
declaration the run reads. admission-validation/v1 validates it at the boundary, and
runs.admission_validation, the policy the merge gate (B.18) asks, decides it again before the
run admits a file. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from admission_validation import SUBJECT, AdmissionValidation, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "admission-validation:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AdmissionValidation, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "validation_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.48): runs.admission_validation judges what the run applies."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the admission validation for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "validation_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"a file is validated once, in full, before it is admitted on {target}"
    return enforce(announce(COMMAND, decision, "validation_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
