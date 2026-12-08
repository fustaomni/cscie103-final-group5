# scripts/authorization_matrix_rel.py
"""The role and authorization matrix is verified for release (D.47, SEC-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-001 only with
its release verdict: the tag's release:verify record is read and validated, then every grant the
release declares is judged by runs.authorization_matrix, the policy the security matrix gate asks
before merge (D.63) and security-matrix:run asks after every job run (D.31). Both must hold
before the verdict, naming the contract, the policy, the enforcement point and the proof, is
recorded. A release whose record is absent, unverified or unreadable, or which declares a grant
no role holds, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from authorization_matrix import SUBJECT, Authorization, judge, observe
from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "security-matrix:release"
OBLIGATION = "SEC-001 REL"
POLICY_PACKAGE = "runs.authorization_matrix"
POINT = "security matrix"
PROOF = "tests/test_sec_001_run.py::test_a_run_breaking_sec_001_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Authorization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "grants_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, SEC-001 judged on the release, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "grants_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=Authorization.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "grants_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
