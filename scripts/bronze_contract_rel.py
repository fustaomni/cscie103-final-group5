# scripts/bronze_contract_rel.py
"""ING-005 is verified for release (B.85, ING-005 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts ING-005 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
bronze declaration is judged again by runs.bronze_contract, the policy the merge gate asks before
merge (B.23) and the run asks where it executes (B.62). Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose bronze breaks the rule, is refused
and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from bronze_contract import SUBJECT, BronzeContract, BronzeContractCheck, judge, observe
from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bronze-contract:release"
OBLIGATION = "ING-005 REL"
POLICY_PACKAGE = "runs.bronze_contract"
POINT = "bronze contract"
PROOF = "tests/test_ing_005_run.py::test_a_run_breaking_ing_005_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BronzeContractCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "bronze_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the bronze declaration judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "bronze_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=BronzeContract.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds ING-005; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "bronze_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
