# scripts/temporal_split_rel.py
"""ML-003 is verified for release (E.29, ML-003 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ML-003 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
temporal split declaration is judged again by runs.temporal_split, the policy its merge gate
(E.13) already asks. Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose declaration the policy refuses, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from temporal_split import SUBJECT, TemporalSplit, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "temporal-split:release"
OBLIGATION = "ML-003 REL"
POLICY_PACKAGE = "runs.temporal_split"
POINT = "temporal split"
PROOF = "tests/test_ml_003_rel.py::test_a_release_without_the_ml_003_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TemporalSplit, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "split_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "split_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=TemporalSplit.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ML-003; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "split_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
