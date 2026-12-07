# scripts/environment_portability_run.py
"""Environment portability holds where the run executes (F.64, INT-006 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declared targets, the
bundle's targets and every resource value the run deploys. environment-portability/v1 validates
them at the boundary, and runs.environment_portability, the policy the merge gate (F.105) asks,
decides them again before the run deploys. Anything that cannot be read refuses.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from environment_portability import (
    BUNDLE,
    ENVIRONMENTS,
    RESOURCES,
    SUBJECT,
    Portability,
    judge,
    observe,
)
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "environment-portability:run"
NAMED = f"{ENVIRONMENTS}, {BUNDLE} or {RESOURCES}/*.yml"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Portability, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "portability_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.64): the bundle the run deploys, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{NAMED} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "portability_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} deploys {len(observed.bundle_targets)} declared target(s)"
    return enforce(announce(COMMAND, decision, "portability_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
