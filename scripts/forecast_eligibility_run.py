# scripts/forecast_eligibility_run.py
"""Forecast-time, horizon and source eligibility hold where the run executes (E.19, ML-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed eligibility
declaration the scoring run reads. forecast-eligibility/v1 validates it at the boundary, and
runs.forecast_eligibility, the policy the merge gate (E.11) asks, decides it again before the run
scores. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from forecast_eligibility import DECLARATION, SUBJECT, ForecastEligibility, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "forecast-eligibility:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ForecastEligibility, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "eligibility_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.19): the eligibility the run reads, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DECLARATION} cannot be observed on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "eligibility_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"forecasts on {target} use only eligible, as-of features for day D+1"
    return enforce(announce(COMMAND, decision, "eligibility_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
