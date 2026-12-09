# scripts/model_reconstruction_rel.py
"""OPS-007 is verified for release (F.94, OPS-007 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts OPS-007 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
rule a rebuilt model is judged by is judged again by runs.model_reconstruction, the policy its
merge gate (F.38) and its run (F.66) already ask. Both must hold before the verdict, naming the
contract, the policy, the enforcement point and the proof, is recorded. A release whose record
is absent, unverified or unreadable, or whose rebuild rule the policy refuses, is refused and
nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from model_reconstruction import (
    SUBJECT,
    ModelReconstruction,
    ModelReconstructionCheck,
    judge,
    observe,
)
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "model-reconstruction:release"
OBLIGATION = "OPS-007 REL"
POLICY_PACKAGE = "runs.model_reconstruction"
POINT = "model reconstruction"
PROOF = "tests/test_ops_007_run.py::test_a_run_breaking_ops_007_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ModelReconstructionCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "rebuild_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the rebuild rule judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "rebuild_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=ModelReconstruction.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds OPS-007; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "rebuild_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
