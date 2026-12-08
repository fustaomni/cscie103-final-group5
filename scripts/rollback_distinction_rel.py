# scripts/rollback_distinction_rel.py
"""OPS-009 is verified for release (F.96, OPS-009 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts OPS-009 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
rollback declaration is judged again by runs.rollback_distinction, the policy its merge gate
(F.40) and its run (F.68) already ask. Both must hold before the verdict, naming the contract,
the policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose rollbacks the policy refuses, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from rollback_distinction import SUBJECT, RollbackDistinction, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "rollback-distinction:release"
OBLIGATION = "OPS-009 REL"
POLICY_PACKAGE = "runs.rollback_distinction"
POINT = "rollback distinction"
PROOF = "tests/test_ops_009_run.py::test_a_run_breaking_ops_009_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RollbackDistinction, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rollbacks_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the rollbacks judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rollbacks_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RollbackDistinction.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds OPS-009; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "rollbacks_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
