# scripts/result_equivalence_run.py
"""PUB-006 is proven where the run executes (B.75, PUB-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed result
equivalence declaration. result-equivalence/v1 validates it at the boundary, and
runs.result_equivalence decides it again before a published result is trusted. A declaration
that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from result_equivalence import SUBJECT, ResultEquivalence, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "result-equivalence:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ResultEquivalence, reason)
    decision = decide(rejected)
    code = "result_equivalence_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.75): the equivalence rule this target publishes under."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the result equivalence declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "result_equivalence_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} trusts a published result only when proven equal"
    return enforce(announce(COMMAND, decision, "result_equivalence_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
