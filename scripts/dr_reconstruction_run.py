# scripts/dr_reconstruction_run.py
"""A reconstruction is named by its checks where the run executes (F.65, OPS-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed record of
the latest reconstruction. dr-reconstruction/v1 validates it at the boundary, and
runs.dr_reconstruction, the policy the merge gate (F.37) asks, decides it again before the run
is marked done. A record that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from dr_reconstruction import RECONSTRUCTION, SUBJECT, DrReconstructionCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "dr-reconstruction:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DrReconstructionCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "reconstruction_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.65): the reconstruction record, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{RECONSTRUCTION} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "reconstruction_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the reconstruction on {target} is named by its checks, outside production"
    return enforce(announce(COMMAND, decision, "reconstruction_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
