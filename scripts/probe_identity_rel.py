# scripts/probe_identity_rel.py
"""SEC-005 is verified for release (D.51, SEC-005 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-005 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
post-publish probe declaration is judged again by runs.probe_identity, the policy its merge
gate (D.20) already asks. Both must hold before the verdict, naming the contract, the policy,
the enforcement point and the proof, is recorded. A release whose record is absent, unverified
or unreadable, or whose probe declaration the policy refuses, is refused and nothing is kept.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from probe_identity import SUBJECT, ProbeIdentity, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "probe-identity:release"
OBLIGATION = "SEC-005 REL"
POLICY_PACKAGE = "runs.probe_identity"
POINT = "probe identity"
PROOF = "tests/test_sec_005_rel.py::test_a_release_without_the_sec_005_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ProbeIdentity, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "probe_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the probe rule judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "probe_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ProbeIdentity.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-005; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "probe_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
