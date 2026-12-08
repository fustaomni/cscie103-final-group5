# scripts/file_identity_run.py
"""Every Enefit file is identified by its content where the run executes (B.47, ING-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed file
identity the ingestion run reads. file-identity/v1 validates it at the boundary, and
runs.file_identity, the policy the merge gate (B.17) asks, decides it again before the run
writes. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from file_identity import SUBJECT, FileIdentity, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "file-identity:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FileIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identity_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.47): the identity the run reads, judged by runs.file_identity."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the file identity for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every file run on {target} is identified by its source and content SHA-256"
    return enforce(announce(COMMAND, decision, "identity_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
