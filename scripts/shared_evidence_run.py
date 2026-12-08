# scripts/shared_evidence_run.py
"""SEC-008 is proven where the run executes (D.39, SEC-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed shared
evidence declaration the run's exporter follows. shared-evidence/v1 validates it at the
boundary, and runs.shared_evidence, the policy the merge gate (D.23) asks, decides it again
before anything is shared. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from shared_evidence import SUBJECT, SharedEvidence, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "shared-evidence:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SharedEvidence, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evidence_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.39): what the shared evidence level may hold on this target."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the shared evidence declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the shared evidence on {target} holds only the allowlisted fields"
    return enforce(announce(COMMAND, decision, "evidence_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
