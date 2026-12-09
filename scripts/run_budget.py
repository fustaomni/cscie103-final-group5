# scripts/run_budget.py
"""Run failure, retries and alerts are gated before merge (F.29, F.3, OPS-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is contracts/run-budget.toml
beside the time budget, retries and alert paths resources/daily_job.yml declares.
run-budget-check/v1 validates both; runs.run_budget refuses a job or a task whose timeout,
duration warning, retry or alert path differs from the declared budget.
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
SUBJECT = "run_budget"
POLICY = ROOT / "policies" / "runs" / "run_budget"
ENTRYPOINT = "data.runs.run_budget.deny"
BUDGET = "contracts/run-budget.toml"
JOB = "resources/daily_job.yml"
COMMAND = "run-budget:gate"
WARNING = "RUN_DURATION_SECONDS"
ABOVE = "GREATER_THAN"


class RunBudget(Contract):
    """run-budget/v1: contracts/run-budget.toml, the time budget every job and task keeps."""

    CONTRACT_ID: ClassVar[str] = "run-budget/v1"
    contract: Literal["run-budget/v1"] = "run-budget/v1"
    job_timeout_seconds: int
    warn_seconds: int
    task_timeout_seconds: int
    max_retries: int
    min_retry_interval_millis: int


class TaskBudget(Contract):
    """One task's timeout and retries as the job declares them."""

    task: str
    timeout_seconds: int | None
    max_retries: int | None
    min_retry_interval_millis: int | None


class JobBudget(Contract):
    """One job's timeout, duration warnings, alert paths and tasks as the bundle declares them."""

    job: str
    timeout_seconds: int | None
    warn_seconds: tuple[int, ...]
    email_on_failure: int
    email_on_warning: int
    slack_on_failure: int
    slack_on_warning: int
    tasks: tuple[TaskBudget, ...]


class RunBudgetCheck(Contract):
    """run-budget-check/v1: the declared budget beside every job the bundle declares."""

    CONTRACT_ID: ClassVar[str] = "run-budget-check/v1"
    contract: Literal["run-budget-check/v1"] = "run-budget-check/v1"
    declared: RunBudget
    jobs: tuple[JobBudget, ...]


class _Rule(Reading):
    """One health rule of a job."""

    metric: str
    op: str
    value: int


class _Health(Reading):
    """A job's health rules."""

    rules: tuple[_Rule, ...] = ()


class _Destination(Reading):
    """One notification destination."""

    destination: str = Field(alias="id")


class _Emails(Reading):
    """A job's email recipients, per event."""

    on_failure: tuple[str, ...] = ()
    on_duration_warning_threshold_exceeded: tuple[str, ...] = ()


class _Webhooks(Reading):
    """A job's webhook destinations, per event."""

    on_failure: tuple[_Destination, ...] = ()
    on_duration_warning_threshold_exceeded: tuple[_Destination, ...] = ()


class _Task(Reading):
    """A job task, read for its key, timeout and retries only."""

    task_key: str
    timeout_seconds: int | None = None
    max_retries: int | None = None
    min_retry_interval_millis: int | None = None


class _Job(Reading):
    """A bundle job, read for its budget, alerts and tasks."""

    timeout_seconds: int | None = None
    health: _Health = Field(default_factory=_Health)
    email_notifications: _Emails = Field(default_factory=_Emails)
    webhook_notifications: _Webhooks = Field(default_factory=_Webhooks)
    tasks: tuple[_Task, ...] = ()


class _Jobs(Reading):
    """The bundle's jobs."""

    jobs: dict[str, _Job] = Field(default_factory=dict)


class _Bundle(Reading):
    """resources/daily_job.yml, read for its jobs."""

    resources: _Jobs


def budget_of(name: str, job: _Job) -> JobBudget:
    """One job's declared limits, alert paths and tasks, as the policy reads them."""
    warn = tuple(
        rule.value for rule in job.health.rules if rule.metric == WARNING and rule.op == ABOVE
    )
    emails, hooks = job.email_notifications, job.webhook_notifications
    tasks = tuple(
        TaskBudget(
            task=task.task_key,
            timeout_seconds=task.timeout_seconds,
            max_retries=task.max_retries,
            min_retry_interval_millis=task.min_retry_interval_millis,
        )
        for task in job.tasks
    )
    return JobBudget(
        job=name,
        timeout_seconds=job.timeout_seconds,
        warn_seconds=warn,
        email_on_failure=len(emails.on_failure),
        email_on_warning=len(emails.on_duration_warning_threshold_exceeded),
        slack_on_failure=len(hooks.on_failure),
        slack_on_warning=len(hooks.on_duration_warning_threshold_exceeded),
        tasks=tasks,
    )


def observe(root: Path = ROOT) -> RunBudgetCheck:
    """The committed budget and every job's declared limits, validated at the boundary."""
    budget = from_document(RunBudget, tomllib.loads((root / BUDGET).read_text(encoding="utf-8")))
    bundle = from_document(_Bundle, yaml.safe_load((root / JOB).read_text(encoding="utf-8")))
    jobs = tuple(budget_of(name, job) for name, job in bundle.resources.jobs.items())
    return RunBudgetCheck(declared=budget, jobs=jobs)


def judge(observed: RunBudgetCheck) -> tuple[Decision, str]:
    """runs.run_budget's decision over the declared budget and the jobs."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RunBudgetCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "budget_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The run budget gate (F.29): observed, judged by runs.run_budget, reported in one pass."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        return _unjudged(f"{BUDGET} or {JOB} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "budget_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.jobs)} job(s), each within the declared budget and alert paths"
    return enforce(announce(COMMAND, decision, "budget_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
