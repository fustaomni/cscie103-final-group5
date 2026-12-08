# scripts/source_lifecycle_run.py
"""Every source keeps its approval lifecycle where the run executes (B.59, ING-010 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed lifecycle
beside every committed approval record, as the run reads them. source-lifecycle/v1 validates
both at the boundary, and runs.source_lifecycle, the policy the merge gate (B.16) asks, decides
again before the run reads a source. A declaration that cannot be read refuses.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from source_lifecycle import SUBJECT, SourceLifecycleCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source-lifecycle:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceLifecycleCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "lifecycle_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.59): the lifecycle the run reads, judged by runs.source_lifecycle."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the source lifecycle for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "lifecycle_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.sources)} sources on {target} follow the approved source lifecycle"
    return enforce(announce(COMMAND, decision, "lifecycle_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
