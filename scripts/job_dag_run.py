# scripts/job_dag_run.py
"""The job runs its declared DAG where the run executes (F.55, INT-003 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the declared DAG beside the
job the run deploys. job-dag/v1 validates both at the boundary, and runs.job_dag, the policy the
merge gate (F.107) asks, decides them again before the job runs. Anything unread refuses.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from command_outcome import announce
from job_dag import DAG, JOB, SUBJECT, JobDagCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "job-dag:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError, yaml.YAMLError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, JobDagCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "dag_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (F.55): the job the run deploys, judged against its declared DAG."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DAG} or {JOB} cannot be read on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dag_run_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the job on {target} runs each task after exactly its declared upstream"
    return enforce(announce(COMMAND, decision, "dag_run_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
