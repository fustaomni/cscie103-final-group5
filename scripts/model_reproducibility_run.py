# scripts/model_reproducibility_run.py
"""A registered run logs what reproduces it where the run executes (E.21, ML-004 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed
reproducibility declaration the training task follows. model-reproducibility/v1 validates it at
the boundary, and runs.model_reproducibility, the policy the merge gate (E.14) asks, decides it
again before a model is registered. A declaration that cannot be read refuses: nothing unread
passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from model_reproducibility import SUBJECT, ModelReproducibility, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "model-reproducibility:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReproducibility, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "repro_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.21): the reproducibility record a registered run keeps, judged."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the reproducibility declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "repro_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"every model registered on {target} logs what reproduces it"
    return enforce(announce(COMMAND, decision, "repro_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
