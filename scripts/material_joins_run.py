# scripts/material_joins_run.py
"""Every material join keeps its declared cardinality where the run executes (C.29, SRC-008 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed join
declaration the run reads. material-joins/v1 validates it at the boundary, and
runs.material_joins, the policy the merge gate (C.19) asks, decides it again before the run
joins. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from material_joins import SUBJECT, MaterialJoinsCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "material-joins:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, MaterialJoinsCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "joins_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (C.29): the joins the run makes, judged by runs.material_joins."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the material joins for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "joins_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.joins)} material join(s) on {target}, each as declared"
    return enforce(announce(COMMAND, decision, "joins_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
