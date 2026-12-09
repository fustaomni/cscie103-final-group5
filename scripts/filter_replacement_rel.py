# scripts/filter_replacement_rel.py
"""SEC-010 is verified for release (D.56, SEC-010 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-010 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
row-filter replacement record is judged again by runs.filter_replacement, the policy its merge
gate (D.25) and its run already ask. Both must hold before the verdict, naming the contract, the
policy, the enforcement point and the proof, is recorded. A release whose record is absent,
unverified or unreadable, or whose replacement the policy refuses, is refused, nothing recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from filter_replacement import (
    SUBJECT,
    FilterReplacement,
    FilterReplacementCheck,
    judge,
    observe,
)
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "filter-replacement:release"
OBLIGATION = "SEC-010 REL"
POLICY_PACKAGE = "runs.filter_replacement"
POINT = "filter replacement"
PROOF = "tests/test_sec_010_run.py::test_a_run_breaking_sec_010_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FilterReplacementCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "replacement_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the replacement judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "replacement_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=FilterReplacement.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-010; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "replacement_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
