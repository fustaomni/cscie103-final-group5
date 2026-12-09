# scripts/storage_layout_run.py
"""Prove ING-007's pair where the run executes (B.63).

Before a run touches landing, staging, monitored or checkpoint paths, the storage layout
declaration is observed and judged by the same policy that gates the merge. A run whose layout
breaks ING-007 is refused, and a run whose declaration cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from storage_layout import ROOT, SUBJECT, StorageLayoutCheck, judge, observe

COMMAND = "storage-layout:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StorageLayoutCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "layout_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the layout a run of target uses, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the storage layout for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "layout_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run keeps staging, monitored and checkpoint paths exclusive"
    return enforce(announce(COMMAND, decision, "layout_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
