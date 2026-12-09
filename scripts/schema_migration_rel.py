# scripts/schema_migration_rel.py
"""SLV-007 is verified for release (B.94, SLV-007 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SLV-007 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
schema migration declaration is judged again by runs.schema_migration, the policy its merge
gate (B.32) and its run already ask. Both must hold before the verdict, naming the contract, the
policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose migration the policy refuses, is refused, nothing recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from schema_migration import SUBJECT, SchemaMigration, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "schema-migration:release"
OBLIGATION = "SLV-007 REL"
POLICY_PACKAGE = "runs.schema_migration"
POINT = "schema migration"
PROOF = "tests/test_slv_007_run.py::test_a_run_breaking_slv_007_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SchemaMigration, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "migration_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the migration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "migration_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=SchemaMigration.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SLV-007; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "migration_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
