# scripts/probe_identity_run.py
"""SEC-005 is proven where the run executes (D.36, SEC-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed probe
identity declaration the post-publish probe runs by. probe-identity/v1 validates it at the
boundary, and runs.probe_identity, the policy the merge gate (D.20) asks, decides it again
before the run reports. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from probe_identity import SUBJECT, ProbeIdentity, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "probe-identity:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ProbeIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "probe_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (D.36): the probe identity the post-publish probe runs by, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the probe identity declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "probe_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} probes each region as its own principal"
    return enforce(announce(COMMAND, decision, "probe_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
