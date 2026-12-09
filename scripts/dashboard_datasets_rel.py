# scripts/dashboard_datasets_rel.py
"""BI-001 is verified for release (D.57, BI-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts BI-001 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
dashboard datasets declaration is judged again by runs.dashboard_datasets, the policy its merge
gate (D.19) already asks. Both must hold before the verdict, naming the contract, the policy,
the enforcement point and the proof, is recorded. A release whose record is absent, unverified
or unreadable, or whose datasets the policy refuses, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from dashboard_datasets import SUBJECT, DashboardDatasets, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "dashboard-datasets:release"
OBLIGATION = "BI-001 REL"
POLICY_PACKAGE = "runs.dashboard_datasets"
POINT = "dashboard datasets"
PROOF = "tests/test_bi_001_rel.py::test_a_release_without_the_bi_001_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DashboardDatasets, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "datasets_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the datasets judged, their verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "datasets_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=DashboardDatasets.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds BI-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "datasets_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
