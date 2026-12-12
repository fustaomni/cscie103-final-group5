# scripts/query_commitment_rel.py
"""SEC-009 is verified for release (D.55, SEC-009 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-009 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
query commitment declaration is judged again by runs.query_commitment, the policy its merge gate
(D.24) already asks. Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose commitment declaration the policy refuses, is refused and nothing is kept.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from query_commitment import SUBJECT, QueryCommitment, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "query-commitment:release"
OBLIGATION = "SEC-009 REL"
POLICY_PACKAGE = "runs.query_commitment"
POINT = "query commitment"
PROOF = "tests/test_sec_009_rel.py::test_a_release_without_the_sec_009_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, QueryCommitment, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "commitment_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the commitment rule judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "commitment_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=QueryCommitment.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-009; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "commitment_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
