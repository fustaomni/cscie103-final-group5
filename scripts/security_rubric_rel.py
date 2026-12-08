# scripts/security_rubric_rel.py
"""SEC-007 is verified for release (D.53, SEC-007 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-007 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
rubric is judged again by runs.security_rubric, the policy the security rubric gate asks before
merge (D.22) and the run asks where it executes (D.38). Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose rubric claims a verdict its
properties do not give, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from security_rubric import SUBJECT, SecurityRubric, SecurityRubricCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "security-rubric:release"
OBLIGATION = "SEC-007 REL"
POLICY_PACKAGE = "runs.security_rubric"
POINT = "security rubric"
PROOF = "tests/test_sec_007_run.py::test_a_run_breaking_sec_007_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SecurityRubricCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rubric_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the rubric judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rubric_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=SecurityRubric.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-007; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "rubric_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
