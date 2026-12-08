# scripts/quality_routing_run.py
"""Quality routing and the integrity backstop hold where the run executes (B.51, SLV-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed routing
declaration the run reads. quality-routing/v1 validates it at the boundary, and
runs.quality_routing, the policy the merge gate (B.25) asks, decides it again before the run
proceeds. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from quality_routing import DECLARATION, SUBJECT, QualityRouting, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "quality-routing:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, QualityRouting, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "routing_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.51): the routing the run reads, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DECLARATION} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "routing_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} routes each quality rule to one disposition"
    return enforce(announce(COMMAND, decision, "routing_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
