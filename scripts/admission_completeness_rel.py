# scripts/admission_completeness_rel.py
"""ING-008 is verified for release (B.95, ING-008 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ING-008 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
admission completeness declaration is judged again by runs.admission_completeness, the policy its
merge gate (B.33) and its run (B.55) already ask. Both must hold before the verdict, naming the
contract, the policy, the enforcement point and the proof, is recorded. A release whose record is
absent, unverified or unreadable, or whose declaration the policy refuses, is refused and nothing
is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from admission_completeness import SUBJECT, AdmissionCompleteness, judge, observe
from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "admission-completeness:release"
OBLIGATION = "ING-008 REL"
POLICY_PACKAGE = "runs.admission_completeness"
POINT = "admission completeness"
PROOF = "tests/test_ing_008_run.py::test_a_run_breaking_ing_008_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AdmissionCompleteness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "admission_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "admission_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=AdmissionCompleteness.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ING-008; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "admission_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
