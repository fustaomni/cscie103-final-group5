# scripts/definition_of_done_run.py
"""Prove GOV-003's pair where the run executes (F.49).

Before a run's evidence is counted, every plan step's owner, backup and evidence is observed
and judged by the same policy that gates the merge. A run whose plan breaks GOV-003 is
refused, and a run whose plan or roles cannot be observed fails closed.
"""

from pathlib import Path

from command_outcome import announce
from definition_of_done import ROOT, SUBJECT, DefinitionOfDone, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

COMMAND = "definition-of-done:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DefinitionOfDone, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "done_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the plan a run of target counts, refusing what breaks or cannot be read."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the definition of done for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "done_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the {target} run counts only steps owned by two roles and evidenced"
    return enforce(announce(COMMAND, decision, "done_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
