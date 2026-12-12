# scripts/bundle_repair.py
"""bundle:repair -- repair a failed prod run of the daily job by its id (F.162).

ONE RUN, REPAIRED IN PLACE. Databricks re-runs a run's failed tasks and their dependents as part
of that same run (jobs repair-run, POST /api/2.2/jobs/runs/repair), and {{job.repair_count}}
rises with it, so a failure injected at one write fails the first attempt and the repair passes.

DECIDE, THEN REPAIR. runs.bundle_repair refuses a run it could not read, a run that has not
failed, and a run of any job but the prod daily job. The repair goes through the Databricks CLI
boundary (D.454), and the run is read again after it: only a run that ends in SUCCESS is
reported repaired; any other end is halted, with the state it ended in.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import call, cli
from environment_portability import deployed_job
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bundle:repair"
SUBJECT = "bundle_repair"
POLICY = ROOT / "policies" / "runs" / "bundle_repair"
ENTRYPOINT = "data.runs.bundle_repair.deny"
JOB = deployed_job("prosumers-daily")
# The daily job times out at 2 h (F.3); the CLI waits no longer for the repaired run to end.
WAIT = "2h"


class RunState(Reading):
    life_cycle_state: str
    result_state: str | None = None


class JobRun(Reading):
    """A job run as Databricks serves it by its id, kept to what the repair decision reads."""

    run_id: int
    run_name: str = ""
    state: RunState


class RepairRequest(Contract):
    """What bundle:repair observed before deciding: the run asked for and what it is."""

    run_id: int
    job: str
    run: JobRun | None


Get = Callable[[int], JobRun | None]
Repair = Callable[[int], None]


def _get(run_id: int) -> JobRun | None:
    """jobs get-run through the CLI boundary: the run as validated, or None when unread."""
    try:
        return cli(JobRun, "jobs", "get-run", str(run_id), "-o", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return None


def _repair(run_id: int) -> None:
    """Re-run every failed task and its dependents in the run; its state, read next, decides."""
    with contextlib.suppress(ToolFailedError):
        call("jobs", "repair-run", str(run_id), "--rerun-all-failed-tasks", "--timeout", WAIT)


def _succeeded(run: JobRun | None) -> bool:
    if run is None:
        return False
    return (run.state.life_cycle_state, run.state.result_state) == ("TERMINATED", "SUCCESS")


def main(
    argv: Sequence[str] | None = None,
    *,
    get: Get = _get,
    repair: Repair = _repair,
) -> int:
    """bundle:repair <run_id> -- the failed run judged, repaired, and read again."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        usage = "usage: mise run run bundle:repair <run_id>"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    run_id = int(args[0])
    request = RepairRequest(run_id=run_id, job=JOB, run=get(run_id))
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or request.run is None:
        code = refusal_code(decision, "repair_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    repair(run_id)
    after = get(run_id)
    data = {**observed, "repaired": None if after is None else after.model_dump(mode="json")}
    if not _succeeded(after):
        ended = "unread"
        if after is not None:
            ended = f"{after.state.life_cycle_state}/{after.state.result_state}"
        message = f"run {run_id} was repaired but ended {ended}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, message)
        return enforce(announce(COMMAND, stopped, "repair_failed", message, data))
    message = f"run {run_id} of {JOB} repaired to SUCCESS"
    return enforce(announce(COMMAND, decision, "repaired", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
