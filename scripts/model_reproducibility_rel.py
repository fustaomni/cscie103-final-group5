# scripts/model_reproducibility_rel.py
"""ML-004 is verified for release (E.30, ML-004 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ML-004 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
model reproducibility declaration is judged again by runs.model_reproducibility, the policy its
merge gate (E.14) already asks. Both must hold before the verdict, naming the contract, the
policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose declaration the policy refuses, is refused and nothing is
recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from model_reproducibility import SUBJECT, ModelReproducibility, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "model-reproducibility:release"
OBLIGATION = "ML-004 REL"
POLICY_PACKAGE = "runs.model_reproducibility"
POINT = "model reproducibility"
PROOF = "tests/test_ml_004_rel.py::test_a_release_without_the_ml_004_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReproducibility, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "model_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "model_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ModelReproducibility.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ML-004; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "model_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
