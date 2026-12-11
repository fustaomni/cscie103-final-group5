# tests/test_job_dag.py
"""The job runs the declared DAG (F.26, INT-003).

REAL OPA JUDGES EVERY PROOF: job-dag-check/v1 validates the observation and runs.job_dag
decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import job_dag
from job_dag import DagTask, JobDagCheck, RunTask

ADMIT = DagTask(task="admit", upstream=(), reads=(), writes=("bronze",))
INGEST = DagTask(task="ingest", upstream=("admit",), reads=("bronze",), writes=("silver",))
JOB = (RunTask(task="admit", depends_on=()), RunTask(task="ingest", depends_on=("admit",)))


def _judged(
    *, declared: tuple[DagTask, ...] = (ADMIT, INGEST), job: tuple[RunTask, ...] = JOB
) -> tuple[str, str]:
    decision, said = job_dag.judge(JobDagCheck(declared=declared, job=job))
    return decision.action, said


def test_a_job_matching_its_declared_dag_proceeds() -> None:
    """F.26: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_dependency_the_dag_does_not_declare_is_refused() -> None:
    """F.26: a job task that depends on a task the DAG does not give it is refused."""
    drifted = (JOB[0], RunTask(task="ingest", depends_on=("admit", "report")))
    action, said = _judged(job=drifted)
    assert action != "proceed"
    assert "ingest depends on tasks the declared DAG does not give it" in said


def test_a_task_reading_a_table_no_upstream_writes_is_refused() -> None:
    """F.26: a task may read only what a task upstream of it writes."""
    unsourced = INGEST.model_copy(update={"reads": ("bronze", "gold")})
    action, said = _judged(declared=(ADMIT, unsourced))
    assert action != "proceed"
    assert "ingest reads gold, which no upstream task writes" in said


def test_the_committed_job_runs_the_declared_dag() -> None:
    """F.26: resources/daily_job.yml on this ref depends exactly as contracts/job-dag.toml says."""
    observed = job_dag.observe()
    assert len(observed.job) == 14, "the daily job does not declare its fourteen tasks"
    decision, said = job_dag.judge(observed)
    assert decision.action == "proceed", said


def test_the_frozen_profile_is_written_upstream_of_its_reader() -> None:
    """F.210: dispositions reads ops_expected_coverage, which ingest_silver writes before it."""
    declared = {task.task: task for task in job_dag.observe().declared}
    assert "ops_expected_coverage" in declared["ingest_silver"].writes, declared["ingest_silver"]
    assert "ops_expected_coverage" in declared["dispositions"].reads, declared["dispositions"]
    assert "ops_daily_completeness" in declared["dispositions"].writes, declared["dispositions"]
