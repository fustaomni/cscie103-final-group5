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

import importlib
import itertools
import tomllib
from pathlib import Path

import yaml

from contract_base import Reading, from_document
from job_dag import DAG, JobDag
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
JOB = ROOT / "resources" / "daily_job.yml"


class _Queue(Reading):
    enabled: bool = False


class _Upstream(Reading):
    task_key: str


class _Wheel(Reading):
    package_name: str
    entry_point: str


class _Task(Reading):
    task_key: str
    environment_key: str | None = None
    depends_on: tuple[_Upstream, ...] = ()
    python_wheel_task: _Wheel | None = None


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


class _Rule(Reading):
    metric: str
    op: str
    value: int


class _Health(Reading):
    rules: tuple[_Rule, ...] = ()


class _Mail(Reading):
    on_failure: tuple[str, ...] = ()
    on_duration_warning_threshold_exceeded: tuple[str, ...] = ()


class _Destination(Reading):
    id: str


class _Hooks(Reading):
    on_failure: tuple[_Destination, ...] = ()
    on_duration_warning_threshold_exceeded: tuple[_Destination, ...] = ()


class _Budget(Reading):
    task_key: str
    timeout_seconds: int | None = None
    max_retries: int | None = None
    min_retry_interval_millis: int | None = None


class _Watched(Reading):
    timeout_seconds: int | None = None
    health: _Health | None = None
    email_notifications: _Mail | None = None
    webhook_notifications: _Hooks | None = None
    tasks: tuple[_Budget, ...] = ()


class _WatchedJobs(Reading):
    jobs: dict[str, _Watched]


class _WatchedBundle(Reading):
    resources: _WatchedJobs


def test_every_alert_path_and_time_budget_is_declared() -> None:
    """F.3: a 2-hour job with a 60-minute warning, 60-minute tasks retried once after 5 minutes,
    and failure and warning alerts that reach email and a Slack destination independently."""
    document = yaml.safe_load(JOB.read_text(encoding="utf-8"))
    (job,) = from_document(_WatchedBundle, document).resources.jobs.values()
    assert job.timeout_seconds == 7200, job.timeout_seconds
    assert job.health is not None, job
    warning = _Rule(metric="RUN_DURATION_SECONDS", op="GREATER_THAN", value=3600)
    assert warning in job.health.rules, job.health
    for task in nonempty(job.tasks):
        budget = (task.timeout_seconds, task.max_retries, task.min_retry_interval_millis)
        assert budget == (3600, 1, 300000), task
    assert job.email_notifications is not None, job
    assert job.email_notifications.on_failure, job.email_notifications
    assert job.email_notifications.on_duration_warning_threshold_exceeded, job
    assert job.webhook_notifications is not None, job
    assert job.webhook_notifications.on_failure, job.webhook_notifications
    assert job.webhook_notifications.on_duration_warning_threshold_exceeded, job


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
    # Every compute task runs on the wheel; the last, a dashboard task, runs none (D.5).
    for task in nonempty(tasks[:-1]):
        assert task.environment_key in wheels, (task.task_key, sorted(wheels))


def test_every_task_names_an_entry_point_the_wheel_declares() -> None:
    """Each task finds its function in the wheel's metadata, never by importing a dashed name."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    bundle = yaml.safe_load((ROOT / "databricks.yml").read_text(encoding="utf-8"))["bundle"]
    assert bundle["name"] == project["name"], (bundle["name"], project["name"])
    points = project["entry-points"]["packages"]
    # Every compute task names a wheel entry point; the last is the dashboard task (D.5).
    for task in nonempty(_job().tasks[:-1]):
        wheel = task.python_wheel_task
        assert wheel is not None, task.task_key
        assert wheel.package_name == "${bundle.name}", wheel
        module, _, function = points[wheel.entry_point].partition(":")
        assert callable(getattr(importlib.import_module(module), function)), wheel


# F.2: the stages the daily DAG runs, in the order the delivery timeline gives them, and
# B.10: the one task of the extension, between reconcile and refresh, and
# F.218: secure_gold, between gold_merge and features, so verify finds the filter bound.
STAGES = (
    "admit_files",
    "ingest_silver",
    "manifest",
    "dispositions",
    "gold_merge",
    "secure_gold",
    "features",
    "model",
    "score",
    "report_staging",
    "verify",
    "publish",
    "probe",
    "reconcile",
    "gold_energy_price",
    "refresh",
)


def test_the_dag_runs_every_stage_in_order() -> None:
    """F.2: each stage is one task, named once, in order; the chain proof keeps them in sequence."""
    assert tuple(task.task_key for task in nonempty(_job().tasks)) == STAGES


class _DashboardTask(Reading):
    dashboard_id: str


class _Refresh(Reading):
    task_key: str
    depends_on: tuple[_Upstream, ...] = ()
    dashboard_task: _DashboardTask | None = None


class _RefreshJob(Reading):
    tasks: tuple[_Refresh, ...] = ()


class _RefreshJobs(Reading):
    jobs: dict[str, _RefreshJob]


class _RefreshBundle(Reading):
    resources: _RefreshJobs


def test_the_dashboard_refresh_is_the_last_task() -> None:
    """D.5: the job ends with a dashboard task refreshing the published dashboard by variable."""
    document = yaml.safe_load(JOB.read_text(encoding="utf-8"))
    (job,) = from_document(_RefreshBundle, document).resources.jobs.values()
    last = nonempty(job.tasks)[-1]
    assert last.task_key == "refresh", last
    declared = from_document(JobDag, tomllib.loads((ROOT / DAG).read_text(encoding="utf-8")))
    (refresh,) = (one for one in nonempty(declared.tasks) if one.task == last.task_key)
    assert [one.task_key for one in last.depends_on] == list(refresh.upstream), last
    assert last.dashboard_task is not None, last
    assert last.dashboard_task.dashboard_id.startswith("${"), last.dashboard_task


class _Parameter(Reading):
    name: str
    default: str


class _Keyworded(Reading):
    named_parameters: dict[str, str] | None = None
    parameters: tuple[str, ...] | None = None


class _Told(Reading):
    task_key: str
    python_wheel_task: _Keyworded | None = None


class _ToldJob(Reading):
    parameters: tuple[_Parameter, ...] = ()
    tasks: tuple[_Told, ...] = ()


class _ToldJobs(Reading):
    jobs: dict[str, _ToldJob]


class _ToldBundle(Reading):
    resources: _ToldJobs


def test_the_run_id_is_a_job_parameter_that_no_wheel_task_names_again() -> None:
    """run_id is declared once, as a job parameter whose default is {{job.run_id}}. No wheel task
    names run_id in its named_parameters, and no wheel task takes positional parameters, to which
    Databricks does not push job parameters down."""
    document = yaml.safe_load(JOB.read_text(encoding="utf-8"))
    (job,) = from_document(_ToldBundle, document).resources.jobs.values()
    declared = [one.default for one in nonempty(job.parameters) if one.name == "run_id"]
    assert declared == ["{{job.run_id}}"], declared
    for task in nonempty(job.tasks):
        wheel = task.python_wheel_task
        if wheel is None:
            continue
        assert wheel.parameters is None, task.task_key
        assert "run_id" not in (wheel.named_parameters or {}), task.task_key


def test_a_task_reads_the_run_id_it_is_given_and_is_manual_without_one() -> None:
    """The settings read --run_id when a task is given it and hold "manual" when it is not."""
    settings = importlib.import_module("prosumers_pipeline.runtime").settings
    base = ["--catalog=cscie103_final_group5", "--schema=prosumers"]
    assert settings([*base, "--run_id=550315892394120"]).run_id == "550315892394120"
    assert settings(base).run_id == "manual"
