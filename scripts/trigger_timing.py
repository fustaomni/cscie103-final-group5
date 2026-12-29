# scripts/trigger_timing.py
"""Enforce OPS-001's pair: the committed trigger timing asked of the committed job (F.28).

The declaration names the job, its Quartz schedule, its time zone and its concurrency. The
bundle must schedule that job at that time in that zone, state whether the schedule is paused,
allow exactly the declared concurrent runs and queue a run that finds the job busy. Databricks
reads an absent pause_status as UNPAUSED, so an unstated pause is refused, never read as a choice.

F.276: the schedule's pause state is also judged per target. databricks.yml is read for each
target's own pause_status for the job, falling back to the job's; the policy refuses a prod that
leaves the schedule paused and any other target that unpauses it.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "trigger_timing"
POLICY = ROOT / "policies" / "runs" / "trigger_timing"
ENTRYPOINT = "data.runs.trigger_timing.deny"
TIMING = "contracts/trigger-timing.toml"
JOB = "resources/daily_job.yml"
TARGETS_FILE = "databricks.yml"
COMMAND = "trigger-timing:gate"


class TriggerTiming(Contract):
    """The committed declaration of when, where and how often the job may run."""

    CONTRACT_ID: ClassVar[str] = "trigger-timing/v1"
    contract: Literal["trigger-timing/v1"]
    job: str = Field(min_length=1)
    quartz_cron_expression: str = Field(min_length=1)
    timezone_id: str = Field(min_length=1)
    max_concurrent_runs: int = Field(ge=1)


class JobTiming(Contract):
    """What the bundle states for the declared job, absent values kept as None."""

    job: str
    quartz_cron_expression: str | None
    timezone_id: str | None
    pause_status: str | None
    max_concurrent_runs: int | None
    queue_enabled: bool | None
    # F.276: each bundle target's effective pause status for the job, by target name.
    targets: dict[str, str | None]


class TriggerTimingCheck(Contract):
    """The declaration beside the job it names, None when the bundle lacks that job."""

    declared: TriggerTiming
    job: JobTiming | None


class _Schedule(Reading):
    quartz_cron_expression: str | None = None
    timezone_id: str | None = None
    pause_status: str | None = None


class _Queue(Reading):
    enabled: bool | None = None


class _Job(Reading):
    max_concurrent_runs: int | None = None
    queue: _Queue = Field(default_factory=_Queue)
    schedule: _Schedule = Field(default_factory=_Schedule)


class _Jobs(Reading):
    jobs: dict[str, _Job] = Field(default_factory=dict)


class _Bundle(Reading):
    resources: _Jobs


class _Target(Reading):
    """F.276: one bundle target, read only for the jobs it overrides."""

    resources: _Jobs = Field(default_factory=_Jobs)


class _Targets(Reading):
    targets: dict[str, _Target]


def _effective(target: _Target, job: str, default: str | None) -> str | None:
    """F.276: the target's own pause status for the job, else the one the job declares."""
    found = target.resources.jobs.get(job)
    stated = None if found is None else found.schedule.pause_status
    return default if stated is None else stated


def observe(root: Path = ROOT) -> TriggerTimingCheck:
    """Read the declaration and the bundle, both validated at the boundary."""
    declared = from_document(
        TriggerTiming, tomllib.loads((root / TIMING).read_text(encoding="utf-8"))
    )
    bundle = from_document(_Bundle, yaml.safe_load((root / JOB).read_text(encoding="utf-8")))
    bundled = yaml.safe_load((root / TARGETS_FILE).read_text(encoding="utf-8"))
    targets = from_document(_Targets, bundled).targets
    found = bundle.resources.jobs.get(declared.job)
    if found is None:
        return TriggerTimingCheck(declared=declared, job=None)
    job = JobTiming(
        job=declared.job,
        quartz_cron_expression=found.schedule.quartz_cron_expression,
        timezone_id=found.schedule.timezone_id,
        pause_status=found.schedule.pause_status,
        max_concurrent_runs=found.max_concurrent_runs,
        queue_enabled=found.queue.enabled,
        targets={
            name: _effective(target, declared.job, found.schedule.pause_status)
            for name, target in targets.items()
        },
    )
    return TriggerTimingCheck(declared=declared, job=job)


def judge(observed: TriggerTimingCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, TriggerTimingCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "timing_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed timing against the committed job, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        return _unjudged(f"{TIMING}, {JOB} or {TARGETS_FILE} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "timing_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{observed.declared.job} runs at its declared time, zone and concurrency"
    return enforce(announce(COMMAND, decision, "timing_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
