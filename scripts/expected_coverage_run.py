# scripts/expected_coverage_run.py
"""The frozen expected-coverage profile holds where the run executes (B.68, COV-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the expected-coverage
declaration as the run reads it. expected-coverage/v1 validates it at the boundary, and
runs.expected_coverage, the policy the merge gate (B.34) asks, refuses a run whose profile was
loosened. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from expected_coverage import COVERAGE, SUBJECT, ExpectedCoverage, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "expected-coverage:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ExpectedCoverage, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coverage_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.68): the frozen profile judged where the run executes."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{COVERAGE} cannot be observed on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coverage_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the frozen expected-coverage profile from {observed.built_from} holds on {target}"
    return enforce(announce(COMMAND, decision, "coverage_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
