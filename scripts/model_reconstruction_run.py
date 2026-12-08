# scripts/model_reconstruction_run.py
"""OPS-007 is proven where the run executes (F.66, OPS-007 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed rule a
rebuilt model is judged by. model-reconstruction/v1 validates it at the boundary, and
runs.model_reconstruction, the policy the merge gate (F.38) asks, decides it again before a
rebuild is named. A rule that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from model_reconstruction import SUBJECT, ModelReconstructionCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "model-reconstruction:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReconstructionCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "reconstruction_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.66): the rule a rebuilt model on this target is judged by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the reconstruction rule cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "reconstruction_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"a model rebuilt on {target} is judged on the same commit and seed"
    return enforce(announce(COMMAND, decision, "reconstruction_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
