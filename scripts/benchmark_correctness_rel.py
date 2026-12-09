# scripts/benchmark_correctness_rel.py
"""OPS-005 is verified for release (F.90, OPS-005 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts OPS-005 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
benchmark protocol is judged again by runs.benchmark_correctness, the policy its merge gate
(F.36) already asks. Both must hold before the verdict, naming the contract, the policy, the
enforcement point and the proof, is recorded. A release whose record is absent, unverified or
unreadable, or whose protocol the policy refuses, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

from benchmark_correctness import SUBJECT, BenchmarkCorrectness, judge, observe
from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "benchmark-correctness:release"
OBLIGATION = "OPS-005 REL"
POLICY_PACKAGE = "runs.benchmark_correctness"
POINT = "benchmark correctness"
PROOF = "tests/test_ops_005_rel.py::test_a_release_without_the_ops_005_verdict_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BenchmarkCorrectness, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "benchmark_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the protocol judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "benchmark_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=BenchmarkCorrectness.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds OPS-005; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "benchmark_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
