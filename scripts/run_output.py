# scripts/run_output.py
"""run:output <run_id> -- why a prod job run failed, read task by task (F.191).

ONE TASK RUN AT A TIME. Databricks serves the output of a single task run only: asked for a job
run with several tasks, jobs get-run-output refuses. So this reads the job run (jobs get-run,
GET /api/2.2/jobs/runs/get), then asks jobs get-run-output for the run id of each task that
failed and keeps its error and error_trace, as the Databricks CLI does when a bundle run fails.

READ ONLY. runs.run_output refuses a run it could not read and a failed task whose output it
could not read, so nothing unread is reported as nothing wrong. Nothing is written.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run:output"
SUBJECT = "run_output"
POLICY = ROOT / "policies" / "runs" / "run_output"
ENTRYPOINT = "data.runs.run_output.deny"
USAGE = "usage: mise run run run:output <run_id>"
INTERNAL = "INTERNAL_ERROR"
FAILED_STATES = ("FAILED", "TIMEDOUT")


class RunState(Reading):
    life_cycle_state: str = ""
    result_state: str | None = None
    state_message: str = ""


class TaskRun(Reading):
    task_key: str
    run_id: int
    state: RunState


class JobRun(Reading):
    """A job run as jobs get-run serves it, kept to its state and its tasks' runs."""

    run_id: int
    state: RunState
    tasks: tuple[TaskRun, ...] = ()


class TaskOutput(Reading):
    """One task run's output as jobs get-run-output serves it: its error, if it failed."""

    error: str = ""
    error_trace: str = ""


class FailedTask(Contract):
    """A task that failed, with the error its own task run reports; None when unread."""

    task_key: str
    run_id: int
    result_state: str | None
    state_message: str
    error: str | None
    error_trace: str | None


class OutputRequest(Contract):
    """What run:output observed before deciding: the run asked for, and its failed tasks."""

    run_id: int
    run: JobRun | None
    failed: tuple[FailedTask, ...]


GetRun = Callable[[int], JobRun | None]
GetOutput = Callable[[int], TaskOutput | None]


def read_run(run_id: int) -> JobRun | None:
    """jobs get-run through the CLI boundary; None when it could not be read."""
    try:
        return cli(JobRun, "jobs", "get-run", str(run_id), "-o", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return None


def read_output(run_id: int) -> TaskOutput | None:
    """jobs get-run-output for one task run; None when it could not be read."""
    try:
        return cli(TaskOutput, "jobs", "get-run-output", str(run_id), "-o", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return None


def _failed(task: TaskRun) -> bool:
    """Failed as the Databricks CLI judges it: an internal error, or a failed or timed-out end."""
    return task.state.life_cycle_state == INTERNAL or task.state.result_state in FAILED_STATES


def failed_tasks(run: JobRun, output: GetOutput) -> tuple[FailedTask, ...]:
    """Each failed task, its error read from its own task run; a skipped task is not one."""
    found: list[FailedTask] = []
    for task in run.tasks:
        if not _failed(task):
            continue
        said = output(task.run_id)
        found.append(
            FailedTask(
                task_key=task.task_key,
                run_id=task.run_id,
                result_state=task.state.result_state,
                state_message=task.state.state_message,
                error=None if said is None else said.error,
                error_trace=None if said is None else said.error_trace,
            )
        )
    return tuple(found)


def main(
    argv: Sequence[str] | None = None,
    *,
    get_run: GetRun = read_run,
    get_output: GetOutput = read_output,
) -> int:
    """run:output <run_id> -- the run read, each failed task's output read, then judged."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    run_id = int(args[0])
    run = get_run(run_id)
    failed = () if run is None else failed_tasks(run, get_output)
    request = OutputRequest(run_id=run_id, run=run, failed=failed)
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or run is None:
        code = refusal_code(decision, "output_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    named = ", ".join(task.task_key for task in failed) or "no task"
    ended = run.state.result_state or run.state.life_cycle_state
    message = f"run {run_id} ended {ended}; failed: {named}"
    return enforce(announce(COMMAND, decision, "output_read", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
