# scripts/filter_replacement_run.py
"""Prove SEC-010's pair where the run executes (D.41).

Before a run proceeds, the filter replacement record is observed and judged by the same policy
that gates the merge. A run whose record breaks SEC-010 is refused, and a run whose record cannot
be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from filter_replacement import ROOT, SUBJECT, FilterReplacementCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "filter-replacement:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FilterReplacementCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "filters_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge what a run of target relies on, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the filter replacement for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "filters_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run holds SEC-010 as declared"
    return enforce(announce(COMMAND, decision, "filters_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
