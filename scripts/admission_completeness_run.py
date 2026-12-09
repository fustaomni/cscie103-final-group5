# scripts/admission_completeness_run.py
"""Prove ING-008's pair where the run executes (B.55).

Before a run proceeds, the admission completeness declaration is observed and judged by the same
policy that gates the merge. A run whose declaration breaks ING-008 is refused, and a run whose
declaration cannot be observed fails closed.
"""

from pathlib import Path

from admission_completeness import ROOT, SUBJECT, AdmissionCompleteness, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "admission-completeness:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AdmissionCompleteness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "admission_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge what a run of target relies on, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the admission completeness for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "admission_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run holds ING-008 as declared"
    return enforce(announce(COMMAND, decision, "admission_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
