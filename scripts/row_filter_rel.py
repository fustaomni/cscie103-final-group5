# scripts/row_filter_rel.py
"""SEC-002 is verified for release (D.48, SEC-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts SEC-002 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
county row filter and its body are judged again by runs.row_filter, the policy the merge gate
asks before merge (D.17) and the run asks where it executes (D.32). Both must hold before the
verdict, naming the contract, the policy, the enforcement point and the proof, is recorded. A
release whose record is absent, unverified or unreadable, or whose filter breaks the rule, is
refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from row_filter import SUBJECT, RowFilter, RowFilterCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "row-filter:release"
OBLIGATION = "SEC-002 REL"
POLICY_PACKAGE = "runs.row_filter"
POINT = "row filter"
PROOF = "tests/test_sec_002_run.py::test_a_run_breaking_sec_002_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RowFilterCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "filter_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the row filter judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "filter_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RowFilter.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds SEC-002; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "filter_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
