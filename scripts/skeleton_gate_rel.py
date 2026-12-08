# scripts/skeleton_gate_rel.py
"""INT-001 is verified for release (F.79, INT-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts INT-001 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
gate, skeleton and registry are judged again by runs.skeleton_gate, the policy the walking
skeleton gate asks before merge (F.21) and the run asks where it executes (F.50). Both must hold
before the verdict, naming the contract, the policy, the enforcement point and the proof, is
recorded. A release whose record is absent, unverified or unreadable, or whose skeleton names an
unregistered contract, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from skeleton_gate import SUBJECT, SkeletonGate, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "walking-skeleton:release"
OBLIGATION = "INT-001 REL"
POLICY_PACKAGE = "runs.skeleton_gate"
POINT = "walking skeleton"
PROOF = "tests/test_int_001_run.py::test_a_run_breaking_int_001_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SkeletonGate, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "skeleton_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the skeleton judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "skeleton_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=SkeletonGate.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds INT-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "skeleton_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
