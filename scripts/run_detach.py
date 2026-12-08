# scripts/run_detach.py
"""run:detach and run:watch -- a declared task run in its own session, then read back (D.428).

A TASK STARTED IN A BROWSER TERMINAL DIES WITH THE TAB: the hangup reaches its whole session.
start_new_session makes the child a session leader, as setsid does, with stdin closed and its
output in a named log, so a dropped connection cannot end it. The end of the FAS OnDemand
session itself still stops it. The gateway ends every run with its run-summary line, so the
log says when the task finished and with which exit code.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from run_task import RunSummary, declared_tasks
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / ".artifacts" / "runs" / "detached"
DETACH = "run:detach"
DETACH_SUBJECT = "run_detach"
DETACH_POLICY = ROOT / "policies" / "runs" / "run_detach"
DETACH_ENTRYPOINT = "data.runs.run_detach.deny"
Command = Callable[[str, Sequence[str]], list[str]]


class DetachedRun(Contract):
    """detached-run/v1: one launch, observed: what ran, whether it was declared, and where."""

    contract: Literal["detached-run/v1"] = "detached-run/v1"
    id: str
    task: str
    args: tuple[str, ...]
    declared: bool
    pid: int | None
    log: str
    started_at: str


class DetachedState(Contract):
    """detached-state/v1: a launch read back: still running, or exited with its code."""

    contract: Literal["detached-state/v1"] = "detached-state/v1"
    id: str
    running: bool
    exit_code: int | None


class _Exit(Reading):
    """The two facts run:watch reads from the gateway's last line; RunSummary owns the line."""

    contract: str
    exit_code: int


SUMMARY_ID = str(RunSummary.model_fields["contract"].default)


def command_for(task: str, args: Sequence[str]) -> list[str]:
    """The task through the recording gateway, so the detached run is recorded too."""
    return ["mise", "run", "run", task, *args]


def launch(
    task: str,
    args: Sequence[str],
    *,
    declared: frozenset[str],
    runs: Path | None = None,
    command: Command = command_for,
) -> DetachedRun:
    """Start a declared task in its own session, and record the launch beside its log."""
    runs = RUNS if runs is None else runs
    run_id = uuid4().hex[:12]
    runs.mkdir(parents=True, exist_ok=True)
    log = runs / f"{run_id}.log"
    started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    known = task in declared
    pid: int | None = None
    if known:
        with log.open("wb") as out:
            child = subprocess.Popen(
                command(task, args),
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        pid = child.pid
    run = DetachedRun(
        id=run_id,
        task=task,
        args=tuple(args),
        declared=known,
        pid=pid,
        log=str(log),
        started_at=started,
    )
    (runs / f"{run_id}.json").write_text(run.model_dump_json(indent=2), encoding="utf-8")
    return run


def _exit_code(log: Path) -> int | None:
    """The exit code the gateway's run-summary names, once it is the log's last line."""
    if not log.exists():
        return None
    lines = [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return None
    try:
        seen = _Exit.model_validate_json(lines[-1])
    except ValidationError:
        return None
    return seen.exit_code if seen.contract == SUMMARY_ID else None


def _alive(pid: int | None) -> bool:
    """Whether the process still exists; a signal of 0 checks without sending one."""
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def watch(run_id: str, *, runs: Path | None = None) -> DetachedState:
    """Read a launch back: exited with its code once the gateway's summary is written."""
    record = (RUNS if runs is None else runs) / f"{run_id}.json"
    run = DetachedRun.model_validate_json(record.read_text(encoding="utf-8"))
    code = _exit_code(Path(run.log))
    if code is not None:
        return DetachedState(id=run_id, running=False, exit_code=code)
    return DetachedState(id=run_id, running=_alive(run.pid), exit_code=None)


def main(argv: Sequence[str] | None = None) -> int:
    """run:detach <task> [args...] -- a declared task started in its own session, judged."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        usage = "usage: run:detach <task> [args...]"
        stopped = halted(DETACH_SUBJECT, DETACH_ENTRYPOINT, DETACH_POLICY, usage)
        return enforce(announce(DETACH, stopped, "usage_invalid", usage, {}))
    run = launch(args[0], args[1:], declared=declared_tasks())
    data: dict[str, object] = run.model_dump(mode="json")
    found = evaluate(run, DETACH_SUBJECT, DETACH_POLICY, DETACH_ENTRYPOINT)
    judged = decide(found)
    if judged.action != "proceed":
        code = refusal_code(judged, "detach_refused")
        return enforce(announce(DETACH, judged, code, reasons(found), data))
    message = f"{run.task} runs as {run.id}; read it back with run:watch {run.id}"
    return enforce(announce(DETACH, judged, "detached", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
