# scripts/report_snapshot_rel.py
"""PUB-002 is verified for release (B.104, PUB-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts PUB-002 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
report snapshot is judged again by runs.report_snapshot, the policy its merge gate (B.42)
already asks. Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose report snapshot the policy refuses, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from report_snapshot import SUBJECT, ReportSnapshot, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "report-snapshot:release"
OBLIGATION = "PUB-002 REL"
POLICY_PACKAGE = "runs.report_snapshot"
POINT = "report snapshot"
PROOF = "tests/test_pub_002_rel.py::test_a_release_without_the_pub_002_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReportSnapshot, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "snapshot_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the report snapshot judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "snapshot_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ReportSnapshot.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds PUB-002; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "snapshot_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
