# scripts/availability_cutoffs_run.py
"""Prove INT-005's pair where the run executes (F.52).

Before a run's batch is admitted, its two declared cutoffs are observed and judged by the same
policy that gates the merge. A run whose cutoffs break INT-005 is refused, and a run whose
cutoffs cannot be observed fails closed.
"""

from pathlib import Path

from availability_cutoffs import ROOT, SUBJECT, AvailabilityCutoffs, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "availability-cutoffs:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AvailabilityCutoffs, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "cutoffs_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the cutoffs a run of target admits by, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the availability cutoffs for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "cutoffs_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run admits by its two declared cutoffs, never by file arrival"
    return enforce(announce(COMMAND, decision, "cutoffs_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
