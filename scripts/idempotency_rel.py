# scripts/idempotency_rel.py
"""INT-002 is verified for release (F.80, INT-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts INT-002 only with
its release verdict: the tag's release:verify record is read and validated, then every committed
two-run record is judged again by runs.idempotency, the policy the idempotency gate asks before
merge (F.106) and the run asks where it executes (F.54). Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose second run changed a business table,
is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import CommandOutcome, announce
from idempotency import SUBJECT, Idempotency, RunRecords, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "idempotency:release"
OBLIGATION = "INT-002 REL"
POLICY_PACKAGE = "runs.idempotency"
POINT = "idempotency"
PROOF = "tests/test_int_002_run.py::test_a_run_breaking_int_002_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunRecords, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "idempotency_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, every two-run record judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    # NOTHING OBSERVED IS NOTHING HELD (F.145): no verdict is kept over records holding no pair.
    if not observed.pairs:
        return _unjudged(f"the release of {tag} holds no two-run record: nothing was checked")
    for pair in observed.pairs:
        decision, why = judge(pair)
        if decision.action != "proceed":
            code = refusal_code(decision, "idempotency_release_refused")
            return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=Idempotency.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    said = f"{tag} holds INT-002 over {len(observed.pairs)} two-run record(s); verdict at {path}"
    kept = CommandOutcome.model_validate(
        {
            "command": COMMAND,
            "outcome": "success",
            "code": "idempotency_release_recorded",
            "message": said,
            "data": {},
        }
    )
    print(kept.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
