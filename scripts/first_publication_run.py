# scripts/first_publication_run.py
"""Prove SEC-003's pair where the run executes (D.34).

Before a run proceeds, the first publication declaration is observed and judged by the same
policy that gates the merge. A run whose declaration breaks SEC-003 is refused, and a run whose
declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from first_publication import ROOT, SUBJECT, FirstPublication, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "first-publication:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FirstPublication, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "publication_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge what a run of target relies on, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the first publication for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "publication_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run holds SEC-003 as declared"
    return enforce(announce(COMMAND, decision, "publication_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
