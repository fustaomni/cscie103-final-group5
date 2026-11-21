# tests/test_daily_job.py
"""One daily job runs the pipeline's tasks in sequence, one run at a time, on serverless (A.14).

ONE RUN AT A TIME, AND NONE LOST. Databricks skips a run that starts while the job is already at
its maximum concurrent runs unless the job queues, so the job allows one run and queues the next:
a second trigger waits for the first instead of overlapping it or vanishing.

IN SEQUENCE, ON THE PACKAGE'S WHEEL. Each task after the first depends on exactly the one before
it, and names an environment whose dependencies install the wheel built from src/, so every task
runs the same prosumers_pipeline code the tests import.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import yaml

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
JOB = ROOT / "resources" / "daily_job.yml"


class _Queue(Reading):
    enabled: bool = False


class _Upstream(Reading):
    task_key: str


class _Task(Reading):
    task_key: str
    environment_key: str | None = None
    depends_on: tuple[_Upstream, ...] = ()


class _Spec(Reading):
    dependencies: tuple[str, ...] = ()


class _Environment(Reading):
    environment_key: str
    spec: _Spec


class _Job(Reading):
    max_concurrent_runs: int | None = None
    queue: _Queue | None = None
    tasks: tuple[_Task, ...] = ()
    environments: tuple[_Environment, ...] = ()


class _Resources(Reading):
    jobs: dict[str, _Job]


class _Bundle(Reading):
    resources: _Resources


def _job() -> _Job:
    assert JOB.is_file(), JOB
    document = yaml.safe_load(JOB.read_text(encoding="utf-8"))
    jobs = from_document(_Bundle, document).resources.jobs
    assert len(jobs) == 1, sorted(jobs)
    return next(iter(jobs.values()))


def test_a_second_run_queues_instead_of_running_or_being_skipped() -> None:
    """One run at a time, and a run that arrives meanwhile waits in the queue."""
    job = _job()
    assert job.max_concurrent_runs == 1, job.max_concurrent_runs
    assert job.queue is not None, job
    assert job.queue.enabled, job.queue


def test_every_task_depends_on_the_one_before_and_names_its_environment() -> None:
    """A chain of tasks, each on an environment that installs the package's wheel."""
    job = _job()
    tasks = nonempty(job.tasks)
    assert tasks[0].depends_on == (), tasks[0]
    for before, task in nonempty(tuple(itertools.pairwise(tasks))):
        assert [one.task_key for one in task.depends_on] == [before.task_key], task
    wheels = {
        one.environment_key
        for one in job.environments
        if any(dependency.endswith(".whl") for dependency in one.spec.dependencies)
    }
    for task in nonempty(tasks):
        assert task.environment_key in wheels, (task.task_key, sorted(wheels))
