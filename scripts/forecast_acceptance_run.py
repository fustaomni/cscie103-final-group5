# scripts/forecast_acceptance_run.py
"""ML-007 is proven where the run executes (E.24, ML-007 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed forecast
acceptance declaration. forecast-acceptance validates it at the boundary, and
runs.forecast_acceptance decides it again before a forecast is accepted. A declaration that
cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from forecast_acceptance import SUBJECT, ForecastAcceptance, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "forecast-acceptance:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ForecastAcceptance, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "acceptance_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.24): the first accepted forecast on this target stays as accepted."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the acceptance declaration cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "acceptance_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the first accepted forecast on {target} is never overwritten by a later one"
    return enforce(announce(COMMAND, decision, "acceptance_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
