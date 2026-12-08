# scripts/identity_smoke_rel.py
"""INT-007 is verified for release (F.78, INT-007 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts INT-007 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
identities and matrix are judged again by runs.identity_smoke, the policy the merge gate asks
before merge (D.65) and the run asks where it executes (F.46). Both must hold before the
verdict, naming the contract, the policy, the enforcement point and the proof, is recorded. A
release whose record is absent, unverified or unreadable, or whose identities break the rule, is
refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from identity_smoke import SUBJECT, IdentityProof, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "identity-smoke:release"
OBLIGATION = "INT-007 REL"
POLICY_PACKAGE = "runs.identity_smoke"
POINT = "identity smoke"
PROOF = "tests/test_int_007_run.py::test_a_run_breaking_int_007_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IdentityProof, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "identities_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the identities judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "identities_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=IdentityProof.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds INT-007; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "identities_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
