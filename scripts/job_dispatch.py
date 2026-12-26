# scripts/job_dispatch.py
"""job:dispatch <job> -- run a deployed prod job through deploy.yml, and name its run (F.189).

A PROD RUN IS CI'S. The prod target needs owner_email, a repository secret no laptop can read
back, so a run started locally could never take every value from its one source. deploy.yml
already holds them all in the production environment; given a job, it deploys main's head and
then runs that job with the governed bundle:run, as the CI principal: validate, deploy, run.

DECIDE, THEN ACT, THEN FOLLOW, as deploy:dispatch does (F.161), whose readers this imports.
runs.job_dispatch allows it only for a job the prod target deploys, a dispatchable deploy.yml
and a main head the quality gate passed. Done only once the workflow run succeeds and
Databricks names the job run it started: the id evidence:record takes.
"""

from __future__ import annotations

import re
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml
from pydantic import RootModel, model_validator

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from databricks_cli import cli
from deploy_dispatch import (
    PASSED,
    REF,
    ROOT,
    UNBINDABLE,
    WORKFLOW,
    DeployRun,
    Gh,
    _deploy_run,
    _gate,
    _gh,
    _head,
    _run_id,
    _triggers,
)
from environment_portability import deployed_job
from library_errors import ToolFailedError, ToolOutputUnreadableError
from retry_recovery import RECOVERY, RetryRecovery
from run_output import FailedTask, failed_tasks, read_output, read_run
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

COMMAND = "job:dispatch"
SUBJECT = "job_dispatch"
POLICY = ROOT / "policies" / "runs" / "job_dispatch"
ENTRYPOINT = "data.runs.job_dispatch.deny"
USAGE = (
    "usage: mise run run job:dispatch <job> [inject] [<kind.name>...] [--target T] [--through N]"
    "   e.g. prosumers_daily schemas.prosumers --target staging --through 5"
)
# F.255: the flags job:dispatch takes, each once and each with a value.
FLAGS = ("--target", "--through")
FOLLOW_POLLS = 540
FOLLOW_SECONDS = 20
SKEW_MS = 60_000
# F.246: the Databricks CLI logs the page of the run bundle:run starts, in either URL form.
RUN_PAGE = re.compile(r"(?:/jobs/\d+/runs/|#job/\d+/run/)(\d+)")

Resolve = Callable[[str], str | None]
Read = Callable[[str, int], int | None]
Output = Callable[[int], tuple[FailedTask, ...] | None]
Points = Callable[[], tuple[str, ...] | None]
Logged = Callable[[Gh, int], int | None]
Targets = Callable[[], tuple[str, ...] | None]


class JobRequest(Contract):
    """What job:dispatch observed before deciding: the job, main's head, the workflow, the gate."""

    job: str
    deployed: str | None
    ref: str
    head: str | None
    workflow: str
    triggers: tuple[str, ...] | None
    gate: str | None
    # F.232: the failure point to inject, empty for none, and every point the contract declares.
    inject: str = ""
    points: tuple[str, ...] | None = ()
    # F.255: the target deploy.yml deploys and runs on, every target it offers, the block to land.
    target: str = "prod"
    targets: tuple[str, ...] | None = ("prod",)
    through: str = ""
    # F.272: the schemas.<name> and volumes.<name> keys deploy.yml unbinds before it deploys.
    unbind: tuple[str, ...] = ()


class _Job(Reading):
    job_id: int


class _Jobs(RootModel[tuple[_Job, ...]]):
    """jobs list answers with a top-level array."""


class _JobRun(Reading):
    run_id: int
    start_time: int = 0


class _JobRuns(RootModel[tuple[_JobRun, ...]]):
    """jobs list-runs answers with a top-level array."""


def _resolve(job: str) -> str | None:
    """The name prod deploys the job under, from its key's stem; None unless exactly one."""
    try:
        return deployed_job(job.replace("_", "-"))
    except (KeyError, OSError, ValueError, yaml.YAMLError):
        return None


def _read(name: str, since: int) -> int | None:
    """The latest run of the deployed job started since the dispatch; None when unread or none."""
    try:
        jobs = cli(_Jobs, "jobs", "list", "--name", name, "--output", "json").root
        if len(jobs) != 1:
            return None
        listed = ("jobs", "list-runs", "--job-id", str(jobs[0].job_id), "--output", "json")
        runs = cli(_JobRuns, *listed).root
    except (ToolFailedError, ToolOutputUnreadableError):
        return None
    started = [one for one in runs if one.start_time >= since]
    return max(started, key=lambda one: one.start_time).run_id if started else None


def _logged(gh: Gh, made: int) -> int | None:
    """F.246: the job run deploy.yml's run started, named by that run's own log, read through gh.

    The CI principal starts the job, so the workflow's log names its run and no member's
    Databricks sign-in is read to learn it. The last page logged is the run bundle:run started.
    """
    code, text = gh(["run", "view", str(made), "--log"])
    if code != 0:
        return None
    found = RUN_PAGE.findall(text)
    return int(found[-1]) if found else None


def _output(run_id: int) -> tuple[FailedTask, ...] | None:
    """Each failed task of the Databricks run with its own error; None when the run is unread."""
    run = read_run(run_id)
    return None if run is None else failed_tasks(run, read_output)


def _points(root: Path = ROOT) -> tuple[str, ...] | None:
    """F.232: every point contracts/retry-recovery.toml declares, as <write>:<before|after>."""
    try:
        text = (root / RECOVERY).read_text(encoding="utf-8")
        declared = from_document(RetryRecovery, tomllib.loads(text))
    except (OSError, ValueError):
        return None
    before = tuple(f"{write}:before" for write in declared.injected_before)
    return before + tuple(f"{write}:after" for write in declared.injected_after)


class _Choice(Reading):
    options: tuple[str, ...] = ()


class _Dispatched(Reading):
    inputs: dict[str, _Choice]


class _Triggers(Reading):
    workflow_dispatch: _Dispatched


class _DeployWorkflow(Reading):
    """deploy.yml as _targets reads it: its workflow_dispatch trigger (F.255)."""

    on: _Triggers

    @model_validator(mode="before")
    @classmethod
    def _named(cls, data: object) -> object:
        """YAML 1.1 reads the bare key on as true, so it is named back before validation."""
        if isinstance(data, dict) and True in data:
            return {("on" if key is True else key): value for key, value in data.items()}
        return data


def _staged(job: str) -> str | None:
    """F.255: the name the staging target deploys the job under; None unless exactly one."""
    try:
        return deployed_job(job.replace("_", "-"), target="staging")
    except (KeyError, OSError, ValueError, yaml.YAMLError):
        return None


def _targets(root: Path = ROOT) -> tuple[str, ...] | None:
    """F.255: every target deploy.yml's target input offers; None when it cannot be read."""
    try:
        text = (root / WORKFLOW).read_text(encoding="utf-8")
        # The parse goes straight into a model, as runs.no_raw_parse requires.
        workflow = _DeployWorkflow.model_validate(yaml.safe_load(text))
    except (OSError, ValueError, yaml.YAMLError):
        return None
    choice = workflow.on.workflow_dispatch.inputs.get("target")
    return None if choice is None else choice.options


def _completed(seen: DeployRun | None) -> bool:
    return seen is not None and seen.status == "completed"


def _observe(
    job: str,
    gh: Gh,
    resolve: Resolve,
    inject: str = "",
    points: Points = _points,
    *,
    target: str = "prod",
    through: str = "",
    stage: Resolve = _staged,
    targets: Targets = _targets,
    unbind: tuple[str, ...] = (),
) -> JobRequest:
    """Everything the decision needs, read before anything is dispatched."""
    head = _head(gh)
    return JobRequest(
        job=job,
        inject=inject,
        points=points() if inject else (),
        # F.255: staging deploys the job under its own suffix; prod keeps its resolver.
        deployed=resolve(job) if target == "prod" else stage(job),
        target=target,
        targets=targets(),
        through=through,
        unbind=unbind,
        ref=REF,
        head=head,
        workflow=WORKFLOW,
        triggers=_triggers(),
        gate=None if head is None else _gate(gh, head),
    )


def _dispatch(
    job: str,
    inject: str = "",
    target: str = "prod",
    through: str = "",
    unbind: Sequence[str] = (),
) -> list[str]:
    """deploy.yml dispatched on main with the job to run, asked to name the run it makes.

    F.232: a declared failure point goes as deploy.yml's inject input, for the run to inject.
    """
    path = f"repos/{{owner}}/{{repo}}/actions/workflows/{Path(WORKFLOW).name}/dispatches"
    dispatched = ["api", "-X", "POST", path, "-f", f"ref={REF}", "-f", f"inputs[job]={job}"]
    if inject:
        dispatched += ["-f", f"inputs[inject]={inject}"]
    # F.255: a staging replay names its target and the landing block it lands through.
    if target != "prod":
        dispatched += ["-f", f"inputs[target]={target}"]
    if through:
        dispatched += ["-f", f"inputs[through]={through}"]
    # F.272: the keys to unbind ride one input, space-separated, as deploy:dispatch sends them.
    if unbind:
        dispatched += ["-f", f"inputs[unbind]={' '.join(unbind)}"]
    return [*dispatched, "-F", "return_run_details=true"]


def _follow(gh: Gh, made: int, sleep: Callable[[float], None]) -> DeployRun | None:
    """The run the dispatch made, followed until it completes or the window closes."""
    seen: DeployRun | None = None
    for _ in range(FOLLOW_POLLS):
        sleep(FOLLOW_SECONDS)
        # GH ACCEPTING IS NOT THE RUN: only the run it made, followed to completed, counts.
        seen = _deploy_run(gh, made) or seen
        if seen is not None and seen.status == "completed":
            break
    return seen


def _succeeded(seen: DeployRun | None) -> bool:
    return seen is not None and seen.status == "completed" and seen.conclusion == PASSED


def _failure(seen: DeployRun | None, made: int, ran: int | None) -> tuple[str, str] | None:
    """Why the job ended without a named run, as a code and a reason; None when it has one."""
    run = f"{WORKFLOW} run {made}"
    if seen is None or seen.status != "completed":
        return "job_unfinished", f"{run} did not complete within the follow window"
    if seen.conclusion != PASSED:
        return "job_failed", f"{run} concluded {seen.conclusion}"
    if ran is None:
        return "run_unfound", f"{run} succeeded, yet Databricks names no job run since it began"
    return None


def _flags(args: list[str]) -> tuple[list[str], dict[str, str]] | None:
    """F.255: --target and --through, each once with a value; the other words stay positional."""
    rest: list[str] = []
    flags: dict[str, str] = {}
    words = iter(args)
    for word in words:
        if word not in FLAGS:
            rest.append(word)
            continue
        value = next(words, None)
        if value is None or word in flags:
            return None
        flags[word] = value
    return rest, flags


def main(
    argv: Sequence[str] | None = None,
    *,
    gh: Gh = _gh,
    resolve: Resolve = _resolve,
    read: Read = _read,
    output: Output = _output,
    sleep: Callable[[float], None] = time.sleep,
    points: Points = _points,
    logged: Logged = _logged,
    stage: Resolve = _staged,
) -> int:
    """job:dispatch <job> [inject] [--target T] [--through N] -- run the job, name its run."""
    parsed = _flags(list(sys.argv[1:] if argv is None else argv))
    # F.272: schemas.<name> and volumes.<name> words are keys to unbind, as deploy:dispatch takes.
    words = [] if parsed is None else parsed[0]
    unbind = tuple(word for word in words if word.startswith(UNBINDABLE))
    named = [word for word in words if word not in unbind]
    if parsed is None or len(named) not in (1, 2):
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    args, flags = named, parsed[1]
    request = _observe(
        args[0],
        gh,
        resolve,
        args[1] if len(args) == 2 else "",
        points,
        target=flags.get("--target", "prod"),
        through=flags.get("--through", ""),
        stage=stage,
        unbind=unbind,
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "job_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    since = int(time.time() * 1000) - SKEW_MS
    asked = (request.job, request.inject, request.target, request.through, request.unbind)
    made = _run_id(*gh(_dispatch(*asked)))
    sent = {**observed, "run": made}
    if made is None:
        reason = f"GitHub named no run for the {WORKFLOW} dispatch of {request.job}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "dispatch_unnamed", reason, sent))
    seen = _follow(gh, made, sleep)
    # F.246: the workflow's own log names the run first; a Databricks read is only a fallback.
    ran = logged(gh, made) if _completed(seen) else None
    if ran is None and _succeeded(seen):
        ran = read(request.deployed or "", since)
    if ran is None and _completed(seen):
        # A FAILED WORKFLOW STILL NAMES ITS RUN (F.191): the job may have started, then failed.
        ran = read(request.deployed or "", since)
    failed = None if ran is None or _succeeded(seen) else output(ran)
    workflow_run = None if seen is None else seen.model_dump(mode="json")
    reported = None if failed is None else [task.model_dump(mode="json") for task in failed]
    named = {**sent, "workflow_run": workflow_run, "databricks_run": ran}
    named["failed_tasks"] = reported
    failure = _failure(seen, made, ran)
    if failure is not None:
        code, reason = failure
        if failed:
            keys = ", ".join(task.task_key for task in failed)
            reason = f"{reason}; Databricks run {ran} failed in {keys}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, code, reason, named))
    where = request.target
    message = f"{request.job} ran on {where} as Databricks run {ran} after {WORKFLOW} run {made}"
    return enforce(announce(COMMAND, decision, "job_ran", message, named))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
