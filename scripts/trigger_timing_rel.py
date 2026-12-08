# scripts/trigger_timing_rel.py
"""OPS-001 is verified for release (F.82, OPS-001 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts OPS-001 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
trigger timing and the job the bundle schedules are judged again by runs.trigger_timing, the
policy its merge gate (F.28) and its run (F.56) already ask. Both must hold before the verdict,
naming the contract, the policy, the enforcement point and the proof, is recorded. A release
whose record is absent, unverified or unreadable, or whose timing the policy refuses, is
refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict
from trigger_timing import SUBJECT, TriggerTiming, TriggerTimingCheck, judge, observe

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "trigger-timing:release"
OBLIGATION = "OPS-001 REL"
POLICY_PACKAGE = "runs.trigger_timing"
POINT = "trigger timing"
PROOF = "tests/test_ops_001_run.py::test_a_run_breaking_ops_001_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TriggerTimingCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "timing_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the timing judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "timing_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=TriggerTiming.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds OPS-001; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "timing_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
