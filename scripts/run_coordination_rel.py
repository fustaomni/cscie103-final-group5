# scripts/run_coordination_rel.py
"""INT-008 is verified for release (F.88, INT-008 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts INT-008 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
coordination declaration is judged again by runs.run_coordination, the policy its merge gate
(F.34) and its run (F.60) already ask. Both must hold before the verdict, naming the contract,
the policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose coordination the policy refuses, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from run_coordination import SUBJECT, RunCoordination, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run-coordination:release"
OBLIGATION = "INT-008 REL"
POLICY_PACKAGE = "runs.run_coordination"
POINT = "run coordination"
PROOF = "tests/test_int_008_run.py::test_a_run_breaking_int_008_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunCoordination, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "coordination_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the coordination judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "coordination_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RunCoordination.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds INT-008; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "coordination_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
