# scripts/regional_matrix_rel.py
"""SEC-004 is verified for release (D.50, SEC-004 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-004 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
regional matrix is judged again by runs.regional_matrix, the policy the merge gate asks before
merge (D.64) and the run asks where it executes (D.33). Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose matrix breaks the rule, is refused
and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from regional_matrix import SUBJECT, RegionalMatrix, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "regional-matrix:release"
OBLIGATION = "SEC-004 REL"
POLICY_PACKAGE = "runs.regional_matrix"
POINT = "regional matrix"
PROOF = "tests/test_sec_004_run.py::test_a_run_breaking_sec_004_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RegionalMatrix, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "matrix_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the regional matrix judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "matrix_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RegionalMatrix.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-004; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "matrix_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
