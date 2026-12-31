# scripts/job_runs.py
"""job:runs <job> -- a deployed job's runs, newest first, read-only (F.284).

ONE JOB, MATCHED ON THE END OF ITS NAME. Development mode prefixes job names, so the job is found
by suffix, as release.py finds it; a name no job or several jobs end with is refused, never guessed.

READ ONLY. jobs list, then jobs list-runs for that one job, through the CLI boundary. runs.job_runs
refuses a listing it could not read, so an unread list is never reported as a job with no runs.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import RootModel

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import Jobs, cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "job:runs"
SUBJECT = "job_runs"
POLICY = ROOT / "policies" / "runs" / "job_runs"
ENTRYPOINT = "data.runs.job_runs.deny"
USAGE = "usage: mise run run job:runs <job>   e.g. prosumers-daily_gh"


class ListedState(Reading):
    life_cycle_state: str = ""
    result_state: str | None = None


class ListedRun(Reading):
    """One run as jobs list-runs serves it, kept to what finds it: id, start, trigger, state."""

    run_id: int
    start_time: int = 0
    trigger: str = ""
    state: ListedState = ListedState()


class ListedRuns(RootModel[tuple[ListedRun, ...]]):
    """jobs list-runs answers with a top-level array."""


class MatchedJob(Contract):
    """A job whose name ends with the name asked for."""

    job_id: int
    name: str


class RunsRequest(Contract):
    """What job:runs observed before deciding: the name, the jobs it matched, and their runs."""

    job: str
    listed: bool
    matched: tuple[MatchedJob, ...]
    runs: tuple[ListedRun, ...] | None


ListJobs = Callable[[], Jobs | None]
ListRuns = Callable[[int], ListedRuns | None]


def read_jobs() -> Jobs | None:
    """jobs list through the CLI boundary; None when it could not be read."""
    try:
        return cli(Jobs, "jobs", "list", "--output", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return None


def read_runs(job_id: int) -> ListedRuns | None:
    """jobs list-runs for one job through the CLI boundary; None when it could not be read."""
    try:
        return cli(ListedRuns, "jobs", "list-runs", "--job-id", str(job_id), "--output", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return None


def observe(job: str, list_jobs: ListJobs, list_runs: ListRuns) -> RunsRequest:
    """The jobs whose names end with job, and the runs of the one that does, newest first."""
    jobs = list_jobs()
    found = () if jobs is None else jobs.root
    matched = tuple(
        MatchedJob(job_id=one.job_id, name=one.settings.name)
        for one in found
        if one.settings.name.endswith(job)
    )
    runs: tuple[ListedRun, ...] | None = None
    if len(matched) == 1:
        listed = list_runs(matched[0].job_id)
        if listed is not None:
            newest = sorted(listed.root, key=lambda one: one.start_time, reverse=True)
            runs = tuple(newest)
    return RunsRequest(job=job, listed=jobs is not None, matched=matched, runs=runs)


def main(
    argv: Sequence[str] | None = None,
    *,
    list_jobs: ListJobs = read_jobs,
    list_runs: ListRuns = read_runs,
) -> int:
    """job:runs <job> -- the one job matched, its runs read, then judged."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].strip():
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request = observe(args[0], list_jobs, list_runs)
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or request.runs is None:
        code = refusal_code(decision, "runs_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    newest = request.runs[0].run_id if request.runs else "none"
    message = f"{len(request.runs)} run(s) of {request.matched[0].name}; newest {newest}"
    return enforce(announce(COMMAND, decision, "runs_listed", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
