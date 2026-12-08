# scripts/violation_quarantine_rel.py
"""SLV-002 is verified for release (B.88, SLV-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SLV-002 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
violation quarantine declaration is judged again by runs.violation_quarantine, the policy its
merge gate (B.26) already asks. Both must hold before the verdict, naming the contract, the
policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose declaration the policy refuses, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from violation_quarantine import SUBJECT, ViolationQuarantine, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "violation-quarantine:release"
OBLIGATION = "SLV-002 REL"
POLICY_PACKAGE = "runs.violation_quarantine"
POINT = "violation quarantine"
PROOF = "tests/test_slv_002_rel.py::test_a_release_without_the_slv_002_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ViolationQuarantine, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "quarantine_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "quarantine_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ViolationQuarantine.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SLV-002; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "quarantine_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
