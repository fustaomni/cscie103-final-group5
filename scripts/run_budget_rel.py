# scripts/run_budget_rel.py
"""OPS-002 is verified for release (F.83, OPS-002 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts OPS-002 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
run budget and every job's timeouts, retries and alert paths are judged again by
runs.run_budget, the policy its merge gate (F.29) and its run (F.57) already ask. Both must hold
before the verdict, naming the contract, the policy, the enforcement point and the proof, is
recorded. A release whose record is absent, unverified or unreadable, or whose budget the
policy refuses, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from release_verdict import ReleaseVerdict, record, verified
from run_budget import SUBJECT, RunBudget, RunBudgetCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run-budget:release"
OBLIGATION = "OPS-002 REL"
POLICY_PACKAGE = "runs.run_budget"
POINT = "run budget"
PROOF = "tests/test_ops_002_run.py::test_a_run_breaking_ops_002_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunBudgetCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "budget_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the budget judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "budget_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=RunBudget.CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds OPS-002; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "budget_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
