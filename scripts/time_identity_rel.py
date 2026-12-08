# scripts/time_identity_rel.py
"""SRC-009 is verified for release (C.31, SRC-009 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SRC-009 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
time identity is judged again by runs.time_identity, the policy the merge gate asks before merge
and the run asks where it executes (C.21). Both must hold before the verdict, naming the
contract, the policy, the enforcement point and the proof, is recorded. A release whose record
is absent, unverified or unreadable, or whose time identity breaks the rule, is refused and
nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from time_identity import SUBJECT, TimeIdentity, TimeIdentityCheck, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "time-identity:release"
OBLIGATION = "SRC-009 REL"
POLICY_PACKAGE = "runs.time_identity"
POINT = "time identity"
PROOF = "tests/test_src_009_run.py::test_a_run_breaking_src_009_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TimeIdentityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "time_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the time identity judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "time_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=TimeIdentity.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SRC-009; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "time_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
