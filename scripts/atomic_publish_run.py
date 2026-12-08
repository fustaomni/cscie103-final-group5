# scripts/atomic_publish_run.py
"""PUB-004 is proven where the run executes (B.76, PUB-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed atomic
publish declaration. atomic-publish/v1 validates it at the boundary, and runs.atomic_publish
decides it again before the run publishes the report. A declaration that cannot be read refuses:
nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from atomic_publish import SUBJECT, AtomicPublish, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "atomic-publish:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AtomicPublish, reason)
    decision = decide(rejected)
    code = "atomic_publish_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.76): the publish rule this target writes the report under."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        reason = f"the atomic publish declaration cannot be read on {target}: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "atomic_publish_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} publishes the report in one atomic commit"
    return enforce(announce(COMMAND, decision, "atomic_publish_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
