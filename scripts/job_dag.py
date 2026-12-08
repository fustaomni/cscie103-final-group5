# scripts/job_dag.py
"""The job runs the declared DAG (F.26, INT-003).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is contracts/job-dag.toml
beside the dependencies resources/daily_job.yml declares. job-dag-check/v1 validates both;
runs.job_dag refuses a task whose dependencies differ from the declared DAG and a task that
reads a table no upstream task writes.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "job_dag"
POLICY = ROOT / "policies" / "runs" / "job_dag"
ENTRYPOINT = "data.runs.job_dag.deny"
DAG = "contracts/job-dag.toml"
JOB = "resources/daily_job.yml"
COMMAND = "job-dag:gate"


class DagTask(Contract):
    """One declared task: its upstream tasks and the tables it reads and writes."""

    task: str
    upstream: tuple[str, ...]
    reads: tuple[str, ...]
    writes: tuple[str, ...]


class JobDag(Contract):
    """job-dag/v1: contracts/job-dag.toml."""

    CONTRACT_ID: ClassVar[str] = "job-dag/v1"
    contract: Literal["job-dag/v1"] = "job-dag/v1"
    tasks: tuple[DagTask, ...]


class RunTask(Contract):
    """One task as the bundle's job declares it, with the tasks it depends on."""

    task: str
    depends_on: tuple[str, ...]


class JobDagCheck(Contract):
    """job-dag-check/v1: the declared DAG beside the job's own dependencies."""

    CONTRACT_ID: ClassVar[str] = "job-dag-check/v1"
    contract: Literal["job-dag-check/v1"] = "job-dag-check/v1"
    declared: tuple[DagTask, ...]
    job: tuple[RunTask, ...]


class _Dependency(Reading):
    """One depends_on entry of a job task."""

    task_key: str


class _Task(Reading):
    """A job task, read for its key and dependencies only."""

    task_key: str
    depends_on: tuple[_Dependency, ...] = ()


class _Job(Reading):
    """A bundle job, read for its tasks."""

    tasks: tuple[_Task, ...] = ()


class _Jobs(Reading):
    """The bundle's jobs."""

    jobs: dict[str, _Job] = Field(default_factory=dict)


class _Bundle(Reading):
    """resources/daily_job.yml, read for its jobs."""

    resources: _Jobs


def tasks_of(bundle: _Bundle) -> tuple[RunTask, ...]:
    """Every task of every job, with the keys of the tasks it depends on."""
    return tuple(
        RunTask(task=task.task_key, depends_on=tuple(d.task_key for d in task.depends_on))
        for job in bundle.resources.jobs.values()
        for task in job.tasks
    )


def observe(root: Path = ROOT) -> JobDagCheck:
    """The committed DAG and the job's dependencies, validated at the boundary."""
    dag = from_document(JobDag, tomllib.loads((root / DAG).read_text(encoding="utf-8")))
    bundle = from_document(_Bundle, yaml.safe_load((root / JOB).read_text(encoding="utf-8")))
    return JobDagCheck(declared=dag.tasks, job=tasks_of(bundle))


def judge(observed: JobDagCheck) -> tuple[Decision, str]:
    """runs.job_dag's decision over the declared DAG and the job."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, JobDagCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "dag_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The job dag gate (F.107): observed, judged by runs.job_dag, reported in one pass."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        return _unjudged(f"{DAG} or {JOB} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "dag_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.job)} job task(s), each wired as the declared DAG"
    return enforce(announce(COMMAND, decision, "dag_matched", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
