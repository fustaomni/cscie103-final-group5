# scripts/record_identity_run.py
"""Prove ING-004's pair where the run executes (B.50).

Before a run proceeds, the record identity declaration is observed and judged by the same policy
that gates the merge. A run whose declaration breaks ING-004 is refused, and a run whose
declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from record_identity import ROOT, SUBJECT, RecordIdentity, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "record-identity:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RecordIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "records_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge what a run of target relies on, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the record identity for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "records_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run holds ING-004 as declared"
    return enforce(announce(COMMAND, decision, "records_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
