# scripts/architecture_diagram_run.py
"""REL-003 is proven where the run executes (F.71, REL-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed architecture
diagram declaration. architecture-diagram validates it at the boundary, and
runs.architecture_diagram decides it again before the diagram is taken as the built system's. A
declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from architecture_diagram import SUBJECT, ArchitectureDiagram, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "architecture-diagram:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ArchitectureDiagram, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "diagram_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.71): the diagram this target's built system is shown by."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the diagram declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "diagram_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the diagram on {target} is drawn from the built system, its DAG and its ERD"
    return enforce(announce(COMMAND, decision, "diagram_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
