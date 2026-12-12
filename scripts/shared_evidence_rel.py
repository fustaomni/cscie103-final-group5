# scripts/shared_evidence_rel.py
"""SEC-008 is verified for release (D.54, SEC-008 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-008 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
shared evidence declaration is judged again by runs.shared_evidence, the policy its merge gate
(D.23) already asks. Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose evidence declaration the policy refuses, is refused and nothing is kept.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from shared_evidence import SUBJECT, SharedEvidence, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "shared-evidence:release"
OBLIGATION = "SEC-008 REL"
POLICY_PACKAGE = "runs.shared_evidence"
POINT = "shared evidence"
PROOF = "tests/test_sec_008_rel.py::test_a_release_without_the_sec_008_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SharedEvidence, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evidence_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the evidence rule judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=SharedEvidence.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-008; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "evidence_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
