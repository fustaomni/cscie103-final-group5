# scripts/run_task.py
"""Run any task through one wrapper that streams its output and records the run (D.17).

EVERY OPERATION GOES THROUGH HERE: mise run run <task> [arguments...]. The task's
stdout and stderr are merged and written to the console line by line as they
arrive, so a person watches it live; the run is recorded in the ledger as
task-run/v1 -- arguments, exit code, duration, a SHA-256 of the whole output and
its last lines -- and a one-line run-summary/v1 closes the console output as data.

THE TASK'S OWN EXIT CODE IS RETURNED. CommandOutcome maps exit codes 0, 1, 2 and 8,
and a task such as check:ruleset gives 2 a meaning of its own, so the outcome carries
only the verdict and the real code travels in task-run/v1. Only 8 is read back: the
contract reserves it for pending, so no task means anything else by it (D.372).
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
import tomllib
import uuid
from collections.abc import Callable, MutableMapping, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, JsonValue, NonNegativeFloat, NonNegativeInt
from securesystemslib.signer import Signer

from command_outcome import EXIT_CODES, CommandOutcome
from contract_base import Contract, Reading, from_document
from gateway_enforcer import Holder, hold, lock_path
from gateway_evaluator import ENTRYPOINT, POLICY, RunRequest, judge
from gateway_recorder import record
from gateway_runner import TaskRun, launch
from repository_identity import check as check_identity
from run_ledger import RunRecord, default_ledger, observed_tree, sealed
from signing import load_signer
from spine import Decision
from toolchain import check as check_toolchain

# NO TASK EVER WAITS ON A PAGER (F.250, ported from the hub's D.790 at f00e48c). gateway_runner
# starts each task on a pseudo-terminal, so git saw a terminal and opened less, which stalled an
# unattended run until someone pressed q. Every task inherits this environment, whoever runs it.
NO_PAGER = {"GIT_PAGER": "cat", "PAGER": "cat"}


def unpaged(environ: MutableMapping[str, str]) -> None:
    """F.250: git reads GIT_PAGER first and other tools read PAGER, so both become cat."""
    environ.update(NO_PAGER)


# THE FOUR ROLES BEHIND TYPED SEAMS (D.143): the enforcer holds, the evaluator judges, the
# runner launches and the recorder seals; this module only composes them, in that order.
__all__ = [
    "ENTRYPOINT",
    "POLICY",
    "ROOT",
    "Holder",
    "RunRequest",
    "RunSummary",
    "TaskRun",
    "_declared",
    "_hold",
    "declared_tasks",
    "lock_path",
    "main",
    "outcome_of",
    "read_only_tasks",
]

ROOT = Path(__file__).resolve().parent.parent
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
# The name the lock was taken under before the split, kept for the callers that still use it.
_hold = hold


class RunSummary(Contract):
    """run-summary/v2: every run's closing line, typed, carrying its evidence (D.108, M44)."""

    contract: Literal["run-summary/v2"] = "run-summary/v2"
    task: str
    exit_code: int
    verdict: str
    run_id: str
    duration_seconds: NonNegativeFloat
    output_lines: NonNegativeInt
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    record_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    previous_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Decision


class _Tasks(Reading):
    """mise.toml, in mise's own format: a Reading (D.147)."""

    tasks: dict[str, JsonValue] = Field(default_factory=dict)


def _declared(root: Path) -> frozenset[str]:
    """The tasks mise.toml declares: the only names the gateway will start."""
    text = (root / "mise.toml").read_text(encoding="utf-8")
    return frozenset(_Tasks.model_validate(tomllib.loads(text)).tasks)


def declared_tasks() -> frozenset[str]:
    return _declared(ROOT)


# THE DISPATCHERS, AND WHERE EACH NAMES ITS TASK (D.491): sibling:run <sibling> <task>, and
# sibling:run-in <sibling> <slug> <task>.
DISPATCH = {"sibling:run": 1, "sibling:run-in": 2}

# ONE LOCK PER TARGET (F.144): a task that changes one worktree, named by its slug at this
# argument, locks that worktree alone, so runs for different slugs from one checkout never
# refuse each other and a second run for the same slug is still a duplicate. worktree:add,
# remove and inspect change the git metadata every worktree shares: they keep the checkout lock.
TARGETED: dict[str, int] = {"worktree:refresh": 0, "worktree:continue": 0}


def _dispatched(task: str, arguments: tuple[str, ...]) -> str | None:
    """The task a dispatcher runs, or None for a task that runs itself."""
    at = DISPATCH.get(task)
    return arguments[at] if at is not None and len(arguments) > at else None


def lock_key(task: str, arguments: tuple[str, ...]) -> str:
    """The name a mutating run's lock is held under: its dispatch, its slug or its task."""
    inner = _dispatched(task, arguments)
    if inner is not None:
        return " ".join((task, *arguments[: DISPATCH[task] + 1]))
    target = TARGETED.get(task)
    if target is not None and len(arguments) > target:
        return f"{task} {arguments[target]}"
    return task


EFFECTS = Path("contracts") / "task-effects.toml"
# THE TASKS THAT REPAIR A STOPPED MERGE (F.184): they still run when task-effects cannot be read,
# because a merge stopped on that very file is when they are needed.
RECOVERY = frozenset({"worktree:conflicts", "worktree:continue", "worktree:apply"})


class _Effects(Contract):
    contract: Literal["task-effects/v1"]
    read_only: tuple[str, ...]


def read_only_tasks(root: Path) -> frozenset[str]:
    """The tasks contracts/task-effects.toml declares read-only; every other task mutates."""
    text = (root / EFFECTS).read_text(encoding="utf-8")
    return frozenset(from_document(_Effects, tomllib.loads(text)).read_only)


def _summarise(run: TaskRun, record: RunRecord, decision: Decision) -> None:
    """The closing line, as a validated contract rather than a dict nobody checked."""
    summary = RunSummary(
        task=run.task,
        exit_code=run.exit_code,
        verdict=record.verdict,
        run_id=record.run_id,
        duration_seconds=run.duration_seconds,
        output_lines=run.output_lines,
        output_sha256=run.output_sha256,
        record_sha256=record.sha256,
        previous_sha256=record.previous_sha256,
        decision=decision,
    )
    sys.stdout.write(summary.model_dump_json() + "\n")


def _held_by(holder: Holder | None) -> str:
    """Who holds the worktree, as it recorded itself; empty when nobody named itself (D.554)."""
    if holder is None:
        return ""
    return f": {holder.task} holds this worktree, pid {holder.pid} since {holder.started_at}"


def _refuse(
    task: str,
    arguments: tuple[str, ...],
    decision: Decision,
    ledger: Path | None,
    signer: Signer | None,
    holder: Holder | None = None,
) -> int:
    """A refused run: nothing launched, the refusal recorded and summarised like any run.

    Refused for a held worktree, it names the holder as that holder recorded itself (D.554).
    """
    run = TaskRun(
        task=task,
        arguments=arguments,
        exit_code=2,
        duration_seconds=0.0,
        output_lines=0,
        output_sha256=EMPTY_SHA256,
        tail=(),
    )
    outcome = CommandOutcome.model_validate(
        {
            "command": task,
            "outcome": "refused",
            "code": "task_refused",
            "message": f"{task} refused: {decision.reason_code}{_held_by(holder)}",
            "data": run.model_dump(mode="json"),
        }
    )
    if holder is not None:
        print(outcome.model_dump_json(indent=2), flush=True)
    _summarise(run, record(outcome, ledger=ledger, signer=signer), decision)
    return 2


def _unrecordable(task: str) -> int:
    """Nothing launched: a sealed ledger takes no unsigned record, and no key here signs (D.464).

    Printed, never recorded: the record is exactly what cannot be written.
    """
    outcome = CommandOutcome(
        command=task,
        outcome="refused",
        code="run_unrecordable",
        message=f"{task} not started: the ledger is sealed and no key published here signs",
        data={"remediation": "publish this machine's key: mise run run keys:provision --device"},
    )
    print(outcome.model_dump_json(indent=2), flush=True)
    return 2


def _resolve(signer: Signer | Literal["published"] | None) -> Signer | None:
    """The published key's signer, or the one given; an unreadable key leaves records unsigned."""
    if not isinstance(signer, str):
        return signer
    try:
        return load_signer(ROOT, Path.home())
    except (OSError, ValueError):
        return None


def main(
    argv: Sequence[str] | None = None,
    *,
    ledger: Path | None = None,
    launcher: Sequence[str] = ("mise", "run"),
    declared: frozenset[str] | None = None,
    read_only: frozenset[str] | None = None,
    signer: Signer | Literal["published"] | None = "published",
    toolchain: Callable[[], Decision] | None = None,
    identity: Callable[[], Decision] | None = None,
) -> int:
    """Run the task, stream it, record it, and return its own exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        raise SystemExit("usage: mise run run <task> [arguments...] -- name the task to run")
    task, arguments = args[0], tuple(args[1:])

    # THE SIGNER IS RESOLVED BEFORE ANYTHING IS JUDGED (D.110): refusals are sealed too.
    active = _resolve(signer)
    # A RUN THAT CANNOT BE RECORDED NEVER STARTS (D.464): a sealed ledger refuses an unsigned
    # append, so with no signer here the task's effect would stand with no record of it.
    if active is None and sealed(ledger or default_ledger()):
        return _unrecordable(task)
    # THE TOOLCHAIN IS JUDGED BEFORE ANY TASK STARTS (D.542): a tool resolved outside the flake's
    # devShell, or below its declared minimum, refuses the run, recorded like any refusal.
    # THE TASK IS NAMED (D.600): the task that repairs the declaration is never refused by it.
    toolchain_decision = toolchain() if toolchain else check_toolchain(task=task)
    if toolchain_decision.action != "proceed":
        return _refuse(task, arguments, toolchain_decision, ledger, active)
    # DECIDE BEFORE ACT (M44): the request is judged first, and only a proceed starts it.
    # Fail-closed: a verdict that cannot be reached refuses exactly as a denial does.
    known = declared_tasks() if declared is None else declared
    # AN UNPARSEABLE TASK-EFFECTS FILE IS REFUSED AS DATA (F.184), never an internal error: every
    # task then counts as mutating, and runs.run_request lets only the recovery tasks through.
    try:
        reads = read_only_tasks(ROOT) if read_only is None else read_only
        unreadable = ""
    except (OSError, ValueError) as problem:
        reads, unreadable = frozenset(), f"{EFFECTS} cannot be read: {problem}"
    # A DISPATCHER TAKES WHAT IT DISPATCHES (D.491): its effect and lock are the inner task's.
    inner = _dispatched(task, arguments)
    mutating = (inner or task) not in reads
    key = lock_key(task, arguments)
    # ONE PINNED REPOSITORY (D.160): a mutation runs only where origin is the declared repository.
    if mutating:
        identity_decision = identity() if identity else check_identity()
        if identity_decision.action != "proceed":
            return _refuse(task, arguments, identity_decision, ledger, active)
    # ONE WRITER PER WORKTREE (D.554): the lock is this worktree's, whichever task takes it; a
    # dispatcher's is the sibling target it names, never this worktree's own.
    # A SLUG'S OWN LOCK (F.144): worktree:refresh and worktree:continue change only the worktree
    # their slug names, so they lock that slug alone; every other task keeps this worktree's lock.
    if inner is not None:
        target = " ".join((task, *arguments[: DISPATCH[task]]))
    elif task in TARGETED:
        target = key
    else:
        target = ""
    # HELD BEFORE DECIDING, UNTIL SEALED (D.149): contention is evidence; a dead run frees it.
    locks = (ledger or default_ledger()).parent / "locks"
    taken = hold(lock_path(locks, ROOT, target), key) if mutating else None
    held = None if taken is None or isinstance(taken, Holder) else taken
    holder = taken if isinstance(taken, Holder) else None
    request = RunRequest(
        task=task,
        declared=task in known,
        mutating=mutating,
        exclusive=held is not None or not mutating,
        effects_readable=not unreadable,
        effects_problem=unreadable,
        recovery=(inner or task) in RECOVERY,
    )
    decision = judge(request)
    try:
        if decision.action != "proceed":
            return _refuse(task, arguments, decision, ledger, active, holder)
        return _launch(task, arguments, decision, ledger, active, launcher)
    finally:
        if held is not None:
            held.close()


TRACEBACK = "Traceback (most recent call last):"
CAUSE = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt))(?::\s?(.*))?$")


def outcome_of(run: TaskRun) -> CommandOutcome:
    """How the task ended, as an outcome; an uncaught exception is internal_error (D.175, R42).

    THE LAST RESORT, IN THE GATEWAY. A task that dies of an uncaught exception prints a traceback
    and no outcome of its own, and was recorded as task_failed, like a task failing on purpose.
    Built from the strings the gateway already holds, so this cannot fail: the cause, the
    exception's type and message, and the traceback itself are kept.
    """
    data = run.model_dump(mode="json")
    if run.exit_code != 0 and TRACEBACK in run.tail:
        start = len(run.tail) - 1 - run.tail[::-1].index(TRACEBACK)
        lines = run.tail[start:]
        trace: list[JsonValue] = list(lines)
        found = [match for line in lines if (match := CAUSE.match(line))]
        kind = found[-1].group(1) if found else "unknown"
        detail = (found[-1].group(2) or "") if found else lines[-1]
        return CommandOutcome(
            command=run.task,
            outcome="failed",
            code="internal_error",
            message=f"{run.task} ended in an uncaught {kind}",
            data={**data, "cause": {"type": kind, "message": detail}, "traceback": trace},
        )
    # EXIT 8 IS PENDING BY CONTRACT (D.372), reserved so no task means anything else by it. Any
    # other non-zero exit stays failed: 2 still carries task-specific meanings.
    if run.exit_code == EXIT_CODES["pending"]:
        return CommandOutcome(
            command=run.task,
            outcome="pending",
            code="task_pending",
            message=f"{run.task} exited {run.exit_code}: not concluded yet",
            data=data,
        )
    succeeded = run.exit_code == 0
    return CommandOutcome(
        command=run.task,
        outcome="success" if succeeded else "failed",
        code="task_succeeded" if succeeded else "task_failed",
        message=f"{run.task} exited {run.exit_code}",
        data=data,
    )


def _launch(
    task: str,
    arguments: tuple[str, ...],
    decision: Decision,
    ledger: Path | None,
    active: Signer | None,
    launcher: Sequence[str],
) -> int:
    """Start the task, stream it, record it, and return its own exit code."""
    # THE TREE THE RUN STARTED ON (D.519): observed before the task can change it, so a gate's
    # pass is recorded for the tree it judged.
    started_on = observed_tree()
    run_id = uuid.uuid4().hex
    unpaged(os.environ)
    run = launch(task, arguments, launcher, run_id)
    outcome = outcome_of(run)
    entry = record(outcome, ledger=ledger, signer=active, observed=started_on, run_id=run_id)
    _summarise(run, entry, decision)
    return run.exit_code


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
