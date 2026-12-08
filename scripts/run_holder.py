# scripts/run_holder.py
"""run:holder -- who holds this worktree's writer lock, read as data, never guessed (F.186).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the writer lock run_task
takes (gateway_enforcer.lock_path, D.554): whether a run holds it now, the holder as it recorded
itself, and whether that pid is alive by a kill(pid, 0) probe. run-holder/v1 carries it, and
runs.run_holder decides: a lock is never called stale while its pid lives, nor free while held.

HELD IS ASKED OF THE LOCK ITSELF. A shared, non-blocking flock conflicts only with a holder's
exclusive one, and is let go at once; the recorded holder is only read, never trusted, as
gateway_enforcer reads it. So ERR_RUN_DUPLICATE_EXECUTION is answered by a recorded read.
"""

from __future__ import annotations

import fcntl
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract
from gateway_enforcer import Holder, lock_path
from run_ledger import default_ledger
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "run_holder"
POLICY_DIR = "policies/runs/run_holder"
ENTRYPOINT = "data.runs.run_holder.deny"
COMMAND = "run:holder"
USAGE = "usage: mise run run run:holder (no arguments)"


class RunHolder(Contract):
    """run-holder/v1: a worktree's writer lock, whether it is held, by whom, and if alive."""

    CONTRACT_ID: ClassVar[str] = "run-holder/v1"
    contract: Literal["run-holder/v1"] = "run-holder/v1"
    lock: str
    held: bool
    holder: Holder | None
    pid_alive: bool | None
    reads_as: Literal["free", "held", "stale"]


def _alive(pid: int) -> bool:
    """kill(pid, 0) sends nothing: no such process is gone; refused permission is alive."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def observe(path: Path) -> RunHolder:
    """The lock at path as it stands: held or not, its recorded holder, and that pid's life."""
    if not path.exists():
        return RunHolder(lock=str(path), held=False, holder=None, pid_alive=None, reads_as="free")
    with path.open("r", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            held = True
        else:
            held = False
            fcntl.flock(handle, fcntl.LOCK_UN)
        recorded = handle.read()
    try:
        holder: Holder | None = Holder.model_validate_json(recorded)
    except ValidationError:
        holder = None
    alive = _alive(holder.pid) if holder is not None else None
    if not held:
        reads_as: Literal["free", "held", "stale"] = "free"
    elif alive is False:
        reads_as = "stale"
    else:
        reads_as = "held"
    return RunHolder(lock=str(path), held=held, holder=holder, pid_alive=alive, reads_as=reads_as)


def _said(seen: RunHolder) -> str:
    """One line a person reads: free, held by whom since when, or stale with its gone pid."""
    holder = seen.holder
    if seen.reads_as == "free":
        return "free: no run holds this worktree's writer lock"
    if holder is None:
        return "held: the holder has not recorded itself yet"
    if seen.reads_as == "stale":
        return (
            f"stale: {holder.task} recorded pid {holder.pid}, which is gone, "
            f"since {holder.started_at}"
        )
    return f"{holder.task} holds this worktree, pid {holder.pid} since {holder.started_at}"


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    locks: Path | None = None,
    policy: Path | None = None,
) -> int:
    """Observe the writer lock, judge the reading, then report it or refuse, naming why."""
    args = list(sys.argv[1:] if argv is None else argv)
    judged_by = policy or ROOT / POLICY_DIR
    if args:
        rejected = schema_verdict(SUBJECT, RunHolder, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    where = locks if locks is not None else default_ledger().parent / "locks"
    observed = observe(lock_path(where, root))
    shown = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, judged_by, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "run_holder_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), shown))
    return enforce(announce(COMMAND, decision, "run_holder_read", _said(observed), shown))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
