# scripts/query_commitment_run.py
"""SEC-009 is proven where the run executes (D.40, SEC-009 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed query
commitment declaration the run's security harness follows. query-commitment/v1 validates it at
the boundary, and runs.query_commitment, the policy the merge gate (D.24) asks, decides it again
before any result is committed. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from query_commitment import SUBJECT, QueryCommitment, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "query-commitment:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, QueryCommitment, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "commitment_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.40): how a security result is bound to its query on this target."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the commitment declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "commitment_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every security result on {target} is committed to the statement that produced it"
    return enforce(announce(COMMAND, decision, "commitment_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
