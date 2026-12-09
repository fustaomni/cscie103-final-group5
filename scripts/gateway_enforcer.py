# scripts/gateway_enforcer.py
"""The gateway's enforcer: one writer lock per worktree, taken before deciding (D.143, D.554).

THE ENFORCEMENT POINT holds no rule of its own. It takes the lock without waiting and, when
another run holds it, reads back who that is; the evaluator then decides over what it saw.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from pydantic import Field, ValidationError

from contract_base import Contract


class Holder(Contract):
    """Who holds a worktree's writer lock, as it recorded itself: read, never trusted (D.554)."""

    task: str = Field(min_length=1)
    pid: int
    started_at: str


def lock_path(locks: Path, root: Path, target: str = "") -> Path:
    """One writer lock per worktree, beside the ledger every worktree shares (D.554).

    Keyed by the canonical worktree root alone, so two different mutating tasks in one worktree
    contend for one lock: D.149 keyed it per task, and a second writer ran beside the first. A
    dispatcher names a target, the sibling its task runs in, and that target is locked instead.
    """
    key = hashlib.sha256(f"{root.resolve()}\0{target}".encode()).hexdigest()[:24]
    return locks / f"{key}.lock"


def hold(path: Path, task: str) -> TextIO | Holder | None:
    """The lock, taken without waiting; when another run holds it, who that is (D.554).

    The holder writes who it is into the file it holds, as publish_lock does, and a contender
    reads that back: only read, never trusted, for the lock itself decides. None: the lock is
    held, but its holder has not recorded itself yet.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.seek(0)
        recorded = handle.read()
        handle.close()
        try:
            return Holder.model_validate_json(recorded)
        except ValidationError:
            return None
    record = Holder(task=task, pid=os.getpid(), started_at=datetime.now(UTC).isoformat())
    handle.seek(0)
    handle.truncate()
    handle.write(record.model_dump_json())
    handle.flush()
    return handle
