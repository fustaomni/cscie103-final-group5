# scripts/evidence_record.py
"""evidence:record -- save a prod run of the daily job as committed evidence (F.159).

RUNS ARE REMOVED, EVIDENCE IS NOT. Databricks removes a job run after 60 days, and the proofs of
F.1, F.6, F.8 and F.9 judge records committed under evidence/. This reads the run Databricks
names by its id (jobs get-run, GET /api/2.2/jobs/runs/get) and keeps what those proofs need:
its job, its life-cycle and result states, its times, its page and each task's outcome.

DECIDE, THEN WRITE. runs.evidence_record refuses a run it could not read, a run not yet in a
terminal life-cycle state, and a run of any job but the daily job as a target deploying main
names it, whose name carries no development prefix; only then is evidence/runs/<run_id>.json
written. THE STAGING REPLAY IS EVIDENCE TOO (F.264): prod and staging both deploy main (F.254), so a
run of either is recorded, and the run_name it keeps says which target ran it.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import cli
from environment_portability import deployed_job
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "evidence:record"
SUBJECT = "evidence_record"
POLICY = ROOT / "policies" / "runs" / "evidence_record"
ENTRYPOINT = "data.runs.evidence_record.deny"
JOB = deployed_job("prosumers-daily")
# The daily job's name under each target that deploys main as the CI principal (F.254); a
# development target never does, so a run of its job stays refused.
JOBS = (JOB, deployed_job("prosumers-daily", target="staging"))
RUNS = Path("evidence") / "runs"

Get = Callable[[int], tuple[int, str]]


class RunState(Reading):
    life_cycle_state: str
    result_state: str | None = None
    state_message: str = ""


class TaskRun(Reading):
    task_key: str
    state: RunState


class RepairAttempt(Reading):
    """One attempt of a run: the original, or a repair bundle:repair made (F.164)."""

    type: str = ""
    state: RunState | None = None


class RecordedRun(Reading):
    """A job run as Databricks serves it by its id, kept to what the evidence proofs read."""

    run_id: int
    job_id: int
    run_name: str = ""
    state: RunState
    start_time: int = 0
    end_time: int = 0
    run_page_url: str = ""
    tasks: tuple[TaskRun, ...] = ()
    repair_history: tuple[RepairAttempt, ...] = ()


class RecordRequest(Contract):
    """What evidence:record observed before deciding: the run asked for and what it is."""

    run_id: int
    job: str
    run: RecordedRun | None
    # Every name the daily job is deployed under by a target that deploys main (F.264).
    jobs: tuple[str, ...] = ()


def _get(run_id: int) -> tuple[int, str]:
    """jobs get-run through the CLI boundary: the run as validated, or a failed read."""
    try:
        # F.247: get-run leaves repair_history out unless asked, and compose reads ORIGINAL there.
        found = cli(RecordedRun, "jobs", "get-run", str(run_id), "--include-history", "-o", "json")
    except (ToolFailedError, ToolOutputUnreadableError):
        return 1, ""
    return 0, found.model_dump_json()


def _read(get: Get, run_id: int) -> RecordedRun | None:
    """The run Databricks names by this id, or None when it could not be read."""
    code, out = get(run_id)
    try:
        return _hostless(RecordedRun.model_validate_json(out)) if code == 0 else None
    except ValidationError:
        return None


def _hostless(run: RecordedRun) -> RecordedRun:
    """The run with its page kept as a workspace-relative address, never the workspace host.

    THE HOST IS IDENTITY (D.52, F.234): contracts/project-identity.toml declares workspace_host
    once, and a committed record holding it is a copy policies/identity refuses. The path, query
    and fragment still name the run's page; the host comes from the declaration when opened.
    """
    parts = urlsplit(run.run_page_url)
    kept = urlunsplit(("", "", parts.path, parts.query, parts.fragment))
    return run.model_copy(update={"run_page_url": kept})


def main(
    argv: Sequence[str] | None = None,
    *,
    get: Get = _get,
    root: Path = ROOT,
) -> int:
    """evidence:record <run_id> -- the run read, judged, and written as evidence."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        usage = "usage: mise run run evidence:record <run_id>"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    run_id = int(args[0])
    request = RecordRequest(run_id=run_id, job=JOB, jobs=JOBS, run=_read(get, run_id))
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or request.run is None:
        code = refusal_code(decision, "record_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    target = root / RUNS / f"{run_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(request.run.model_dump_json(indent=2) + "\n", encoding="utf-8")
    message = f"run {run_id} of {request.run.run_name} recorded at {RUNS / target.name}"
    return enforce(announce(COMMAND, decision, "recorded", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
