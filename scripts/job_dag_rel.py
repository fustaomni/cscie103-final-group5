# scripts/job_dag_rel.py
"""INT-003 is verified for release (F.81, INT-003 REL).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. A release of a tag counts INT-003 only with
its release verdict: the tag's release:verify record is read and validated, then the committed
DAG declaration and the job it governs are judged again by runs.job_dag, the policy the job
dag gate asks before merge (F.107) and the run asks where it executes (F.55). Both must hold
before the verdict, naming the contract, the policy, the enforcement point and the proof, is
recorded. A release whose record is absent, unverified or unreadable, or whose job waits on
upstream its declared DAG does not give it, is refused and nothing is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from job_dag import SUBJECT, JobDagCheck, judge, observe
from release_verdict import ReleaseVerdict, record, verified
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "job-dag:release"
OBLIGATION = "INT-003 REL"
CONTRACT_ID = "job-dag/v1"
POLICY_PACKAGE = "runs.job_dag"
POINT = "job dag"
PROOF = "tests/test_int_003_run.py::test_a_run_breaking_int_003_is_refused"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, JobDagCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "dag_unverified", reasons(rejected), {}))


def main(tag: str, *, root: Path = ROOT) -> int:
    """release <tag>: the verified record read, the job's DAG judged, its verdict kept."""
    try:
        released = verified(root, tag)
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the release of {tag} cannot be verified: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dag_release_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    verdict = ReleaseVerdict(
        tag=tag,
        commit=released.evidence.commit,
        obligation=OBLIGATION,
        contract_id=CONTRACT_ID,
        policy=POLICY_PACKAGE,
        enforcement_point=POINT,
        proof=PROOF,
    )
    path = record(root, verdict)
    message = f"{tag} holds INT-003; its release verdict is recorded at {path}"
    return enforce(announce(COMMAND, decision, "dag_release_recorded", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(sys.argv[1] if len(sys.argv) > 1 else "")))
