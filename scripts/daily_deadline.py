# scripts/daily_deadline.py
"""Enforce OPS-003's pair: the daily job ends by its publication deadline (F.33).

The declaration names the job, its 11 PM ET publication deadline and the four statuses a run
can end in: ON_TIME, LATE, MISSED and TIMED_OUT. The bundle must schedule that job at one fixed
daily start in the declared zone with a job timeout, and that start plus the timeout must end
by the deadline, so a run that times out still ends in time to be judged, never left running.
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
SUBJECT = "daily_deadline"
POLICY = ROOT / "policies" / "runs" / "daily_deadline"
ENTRYPOINT = "data.runs.daily_deadline.deny"
DEADLINE = "contracts/daily-deadline.toml"
JOB = "resources/daily_job.yml"
COMMAND = "daily-deadline:gate"


class DailyDeadline(Contract):
    """The committed declaration of the job's publication deadline and its run statuses."""

    CONTRACT_ID: ClassVar[str] = "daily-deadline/v1"
    contract: Literal["daily-deadline/v1"]
    job: str = Field(min_length=1)
    deadline: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    timezone_id: str = Field(min_length=1)
    statuses: list[str] = Field(min_length=1)


class DailyDeadlineCheck(Contract):
    """The declaration beside what the bundle states for its job, absent values kept as None."""

    job: str
    statuses: list[str]
    timezone_id: str
    deadline_minute: int
    present: bool
    start_minute: int | None
    bundle_timezone: str | None
    timeout_seconds: int | None


class _Schedule(Reading):
    quartz_cron_expression: str | None = None
    timezone_id: str | None = None


class _Job(Reading):
    timeout_seconds: int | None = None
    schedule: _Schedule = Field(default_factory=_Schedule)


class _Jobs(Reading):
    jobs: dict[str, _Job] = Field(default_factory=dict)


class _Bundle(Reading):
    resources: _Jobs


def _start_minute(cron: str | None) -> int | None:
    """The minute of the day a Quartz expression fires, or None when it has no single one."""
    fields = (cron or "").split()
    if len(fields) < 3 or not (fields[1].isdigit() and fields[2].isdigit()):
        return None
    return int(fields[2]) * 60 + int(fields[1])


def observe(root: Path = ROOT) -> DailyDeadlineCheck:
    """Read the declaration and the bundle, both validated at the boundary."""
    declared = from_document(
        DailyDeadline, tomllib.loads((root / DEADLINE).read_text(encoding="utf-8"))
    )
    bundle = from_document(_Bundle, yaml.safe_load((root / JOB).read_text(encoding="utf-8")))
    hours, minutes = declared.deadline.split(":")
    found = bundle.resources.jobs.get(declared.job)
    schedule = found.schedule if found is not None else _Schedule()
    return DailyDeadlineCheck(
        job=declared.job,
        statuses=declared.statuses,
        timezone_id=declared.timezone_id,
        deadline_minute=int(hours) * 60 + int(minutes),
        present=found is not None,
        start_minute=_start_minute(schedule.quartz_cron_expression),
        bundle_timezone=schedule.timezone_id,
        timeout_seconds=found.timeout_seconds if found is not None else None,
    )


def judge(observed: DailyDeadlineCheck) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, DailyDeadlineCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "deadline_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed deadline against the committed job, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        return _unjudged(f"{DEADLINE} or {JOB} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "deadline_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{observed.job} ends by its publication deadline"
    return enforce(announce(COMMAND, decision, "deadline_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
