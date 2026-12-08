# scripts/schema_migration_run.py
"""Every schema change stays a nullable addition where the run executes (B.67, SLV-007 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declaration the run
reads; schema-migration/v1 validates it, runs.schema_migration decides, and a run whose
declaration breaks it, or that cannot read it, exits non-zero before it migrates.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from schema_migration import SUBJECT, SchemaMigration, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "schema-migration:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SchemaMigration, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "migration_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """Judge the declaration the run reads on target, refusing what cannot be observed."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the schema migration for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "migration_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the run on {target} migrates schemas only by nullable additions"
    return enforce(announce(COMMAND, decision, "migration_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
