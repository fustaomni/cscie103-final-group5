# scripts/numbered_materialization_rel.py
"""ING-003 is verified for release (B.82, ING-003 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ING-003 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
numbered materialization declaration is judged again by runs.numbered_materialization, the
policy its merge gate (B.20) and its run (B.49) already ask. Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose declaration the policy refuses, is
refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from numbered_materialization import SUBJECT, NumberedMaterialization, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "numbered-materialization:release"
OBLIGATION = "ING-003 REL"
POLICY_PACKAGE = "runs.numbered_materialization"
POINT = "numbered materialization"
PROOF = "tests/test_ing_003_run.py::test_a_run_breaking_ing_003_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, NumberedMaterialization, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "materialization_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "materialization_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=NumberedMaterialization.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ING-003; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "materialization_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
