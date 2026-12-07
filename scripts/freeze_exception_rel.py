# scripts/freeze_exception_rel.py
"""GOV-004 is verified for release (F.91, GOV-004 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts GOV-004 only with
its release verdict: the tag's release:verify record is read and validated, then the release
candidate is judged again by runs.freeze_exception beside the committed exceptions, the policy
the freeze gate asks before merge (F.109) and the deploy asks before it ships (F.63). Both must
hold before the verdict, naming the contract, the policy, the enforcement point and the proof,
is recorded. A release whose record is absent, unverified or unreadable, that carries no
candidate, or whose candidate changed undeclared paths after the freeze, is refused and nothing
is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from freeze_exception import CANDIDATE, SUBJECT, FrozenRelease, candidate, judge
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "freeze-exception:release"
OBLIGATION = "GOV-004 REL"
POLICY_PACKAGE = "runs.freeze_exception"
POINT = "freeze exception"
PROOF = "tests/test_gov_004_run.py::test_a_run_breaking_gov_004_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FrozenRelease, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "freeze_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the candidate judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = candidate(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    if observed is None:
        return _unjudged(f"the release of {tag} carries no candidate at {CANDIDATE}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "freeze_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=FrozenRelease.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds GOV-004; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "freeze_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
