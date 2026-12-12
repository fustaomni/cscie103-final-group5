# scripts/expected_coverage_rel.py
"""COV-001 is verified for release (B.96, COV-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts COV-001 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
expected-coverage profile is judged again by runs.expected_coverage, the policy its merge gate
(B.34) and its run (B.68) already ask. Both must hold before the verdict, naming the contract,
the policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose profile the policy refuses, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from expected_coverage import SUBJECT, ExpectedCoverage, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "expected-coverage:release"
OBLIGATION = "COV-001 REL"
POLICY_PACKAGE = "runs.expected_coverage"
POINT = "expected coverage"
PROOF = "tests/test_cov_001_run.py::test_a_run_breaking_cov_001_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ExpectedCoverage, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coverage_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the profile judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coverage_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ExpectedCoverage.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds COV-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "coverage_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
