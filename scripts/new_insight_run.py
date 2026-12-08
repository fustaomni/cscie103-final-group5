# scripts/new_insight_run.py
"""REL-004 is proven where the run executes (F.72, REL-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed new insight
declaration the gold run builds. new-insight/v1 validates it at the boundary, and
runs.new_insight, the policy the merge gate (F.44) asks, decides it again before the run
writes. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from new_insight import SUBJECT, NewInsight, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "new-insight:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, NewInsight, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "insight_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.72): the insight the gold run builds, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the insight declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "insight_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the gold run on {target} builds the declared insight and one extension table"
    return enforce(announce(COMMAND, decision, "insight_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
