# tests/test_triggers.py
"""The daily job is schedule-only; a separate arrival job runs it when a file lands (F.13).

A job holds one trigger, so the schedule stays on the daily job and a second job carries the
file arrival trigger on the raw volume, debounced so a batch of files starts one run, and runs
the daily job through a run_job_task rather than repeating its tasks. Only the runtime
principal writes the monitored and checkpoint volumes.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
DAILY = "${resources.jobs.prosumers_daily.id}"
RUNTIME = "${var.runtime_principal}"
WRITES = {"WRITE_VOLUME", "ALL_PRIVILEGES", "MANAGE"}


class _Arrival(Reading):
    url: str
    wait_after_last_change_seconds: int | None = None


class _Trigger(Reading):
    file_arrival: _Arrival | None = None


class _RunJob(Reading):
    job_id: str


class _Task(Reading):
    task_key: str
    run_job_task: _RunJob | None = None


class _Job(Reading):
    trigger: _Trigger | None = None
    schedule: dict[str, object] | None = None
    tasks: tuple[_Task, ...] = ()


class _Grant(Reading):
    principal: str
    privileges: tuple[str, ...] = ()


class _Volume(Reading):
    grants: tuple[_Grant, ...] = ()


class _Resources(Reading):
    jobs: dict[str, _Job] = Field(default_factory=dict)
    volumes: dict[str, _Volume] = Field(default_factory=dict)


class _Bundle(Reading):
    resources: _Resources = Field(default_factory=_Resources)


def _resources() -> _Resources:
    jobs: dict[str, _Job] = {}
    volumes: dict[str, _Volume] = {}
    for path in nonempty(tuple(sorted((ROOT / "resources").glob("*.yml")))):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        found = from_document(_Bundle, document).resources
        jobs.update(found.jobs)
        volumes.update(found.volumes)
    return _Resources(jobs=jobs, volumes=volumes)


def test_the_arrival_job_runs_only_for_an_eligible_file_arrival() -> None:
    """F.13: one debounced job watches the raw volume and runs the daily job, which keeps its
    schedule and carries no trigger of its own."""
    jobs = _resources().jobs
    daily = jobs["prosumers_daily"]
    assert daily.schedule is not None, daily
    assert daily.trigger is None, daily
    arrivals = [job.trigger.file_arrival for job in jobs.values() if job.trigger is not None]
    watching = [(name, job) for name, job in jobs.items() if job.trigger is not None]
    assert len(watching) == 1, sorted(jobs)
    (arrival,) = arrivals
    assert arrival is not None, watching
    assert arrival.url.startswith("/Volumes/${var.catalog}/"), arrival.url
    assert "prosumers_raw" in arrival.url, arrival.url
    assert (arrival.wait_after_last_change_seconds or 0) > 0, arrival
    ((_, job),) = watching
    runs = [task.run_job_task for task in nonempty(job.tasks)]
    assert runs == [_RunJob(job_id=DAILY)], runs


def test_no_person_holds_write_on_the_monitored_volume() -> None:
    """F.13: on the raw and checkpoint volumes only the runtime principal may write."""
    volumes = _resources().volumes
    for key in ("prosumers_raw", "prosumers_checkpoints"):
        assert key in volumes, sorted(volumes)
        grants = volumes[key].grants
        writers = {grant.principal for grant in grants if WRITES & set(grant.privileges)}
        assert writers == {RUNTIME}, (key, writers)
