# scripts/stream_offsets_rel.py
"""SLV-006 is verified for release (B.92, SLV-006 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SLV-006 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
stream-offsets declaration is judged again by runs.stream_offsets, the policy its merge gate
(B.30) and its run (B.65) already ask. Both must hold before the verdict, naming the contract,
the policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose streams the policy refuses, is refused.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from stream_offsets import SUBJECT, StreamOffsets, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "stream-offsets:release"
OBLIGATION = "SLV-006 REL"
POLICY_PACKAGE = "runs.stream_offsets"
POINT = "stream offsets"
PROOF = "tests/test_slv_006_run.py::test_a_run_breaking_slv_006_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StreamOffsets, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "stream_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the streams judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "stream_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=StreamOffsets.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SLV-006; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "stream_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
