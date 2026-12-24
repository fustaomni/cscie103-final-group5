# scripts/run_logs.py
"""run:logs <run id> -- a failed workflow run, read by its id, as data (F.201).

A DEPLOY RUN NO PULL REQUEST HOLDS. deploy:dispatch named run 48549412034 of deploy.yml on main
as failed, and pr:logs reads only the runs on a pull request's or the checkout's own head. This
reads the run by its id: gh run view --json for its jobs and steps, then --log-failed, parsed by
pr:logs' own parser, and runs.run_logs names every step or job that ended unsuccessfully and
every error line it logged.

UNREAD IS NEVER EXPLAINED. An answer gh could not give, or that does not parse, is refused, and
so is a failed run that names no step and logs no error line.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import Field, ValidationError

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from job_dispatch import Logged, _logged
from pr_logs import NOT_SUCCESSFUL, FailedStep, parse_log, signals
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "run:logs"
SUBJECT = "run_logs"
POLICY = ROOT / "policies" / "runs" / "run_logs"
ENTRYPOINT = "data.runs.run_logs.deny"
GH_DEADLINE = 120.0
USAGE = "usage: mise run run run:logs <workflow run id>   e.g. 48549412034"

Gh = Callable[[list[str]], tuple[int, str]]


class RunLogsRequest(Contract):
    """What run:logs observed: the run, whether gh answered, why it ended, what it logged."""

    run: int
    readable: bool
    conclusion: str | None
    head: str
    url: str
    not_successful: tuple[str, ...]
    steps: tuple[FailedStep, ...]
    signals: tuple[str, ...]
    cancelled: bool = False
    never_ran: tuple[str, ...] = ()


class _Step(Reading):
    name: str
    conclusion: str | None = None


class _Job(Reading):
    name: str
    conclusion: str | None = None
    steps: tuple[_Step, ...] = ()


class _View(Reading):
    status: str
    conclusion: str | None = None
    head_sha: str = Field(default="", alias="headSha")
    url: str = ""
    jobs: tuple[_Job, ...] = ()


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


# F.223: a cancelled run stops its jobs; a job or step it stopped never failed.
CANCELLED = "cancelled"
STOPPED = frozenset({"cancelled", "skipped"})


def _ended(view: _View, *, besides: frozenset[str] = frozenset()) -> tuple[str, ...]:
    """Every job and step that ended other than in success, by name, besides those named."""
    named: list[str] = []
    for job in view.jobs:
        if not job.steps and job.conclusion in NOT_SUCCESSFUL and job.conclusion not in besides:
            named.append(f"{job.name}: {job.conclusion}, no step ran")
        named += [
            f"{job.name} / {step.name}: {step.conclusion}"
            for step in job.steps
            if step.conclusion in NOT_SUCCESSFUL and step.conclusion not in besides
        ]
    return tuple(named)


def _never_ran(view: _View) -> tuple[str, ...]:
    """F.223: the jobs a cancelled run stopped before any of their steps failed."""
    return tuple(
        job.name
        for job in view.jobs
        if job.conclusion in STOPPED and not any(s.conclusion == "failure" for s in job.steps)
    )


def observe(number: int, gh: Gh) -> RunLogsRequest:
    """The run's jobs, steps and failed-step lines, or an unreadable request."""
    fields = "status,conclusion,headSha,url,jobs"
    code, out = gh(["run", "view", str(number), "--json", fields])
    try:
        view = _View.model_validate_json(out) if code == 0 else None
    except ValidationError:
        view = None
    if view is None:
        return RunLogsRequest(
            run=number,
            readable=False,
            conclusion=None,
            head="",
            url="",
            not_successful=(),
            steps=(),
            signals=(),
        )
    cancelled = view.conclusion == CANCELLED
    steps: tuple[FailedStep, ...] = ()
    if view.conclusion in NOT_SUCCESSFUL:
        code, out = gh(["run", "view", str(number), "--log-failed"])
        steps = parse_log(out) if code == 0 else ()
    return RunLogsRequest(
        run=number,
        readable=True,
        conclusion=view.conclusion,
        head=view.head_sha,
        url=view.url,
        not_successful=_ended(view, besides=STOPPED if cancelled else frozenset()),
        steps=steps,
        signals=signals(steps),
        cancelled=cancelled,
        never_ran=_never_ran(view) if cancelled else (),
    )


def main(argv: Sequence[str] | None = None, *, gh: Gh = _gh, logged: Logged = _logged) -> int:
    """run:logs <run id> -- name why the run ended, refusing what is unread."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request = observe(int(args[0]), gh)
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "run_cancelled" if request.cancelled else "run_failed")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"run {request.run} concluded {request.conclusion}"
    # F.257: the job run a deploy.yml run started, named by its own log as job:dispatch reads it.
    ran = logged(gh, request.run)
    if ran is not None:
        message = f"{message}; it started Databricks run {ran}"
    named = {**data, "databricks_run": ran}
    return enforce(announce(COMMAND, decision, "run_passed", message, named))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
