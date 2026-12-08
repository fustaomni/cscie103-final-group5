# scripts/publish_ledger_run.py
"""PUB-005 is proven where the run executes (B.77, PUB-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed publish
ledger declaration. publish-ledger/v1 validates it at the boundary, and runs.publish_ledger
decides it again before the run repairs, probes and publishes. A declaration that cannot be read
refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from publish_ledger import SUBJECT, PublishLedger, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "publish-ledger:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, PublishLedger, reason)
    decision = decide(rejected)
    code = "publish_ledger_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.77): the ledger rule this target repairs and probes under."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the publish ledger declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "publish_ledger_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} repairs and probes the ledger before new work"
    return enforce(announce(COMMAND, decision, "publish_ledger_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
