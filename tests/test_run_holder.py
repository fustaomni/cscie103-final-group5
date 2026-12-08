# tests/test_run_holder.py
"""F.186: run:holder reads a worktree's writer lock as data: free, held by whom, or stale.

Nothing is faked: the lock is taken with gateway_enforcer.hold, as run_task takes it, and the
real runs.run_holder policy judges every reading.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import run_holder
from gateway_enforcer import Holder, hold, lock_path

# NO SYSTEM HANDS OUT THIS PID: above Linux's pid_max ceiling (2**22) and macOS's, so the
# kill(pid, 0) probe answers no such process.
GONE = 2_147_483_647


def test_a_held_lock_names_its_task_pid_and_start(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A lock a live run holds is read as held, naming its task, pid and start."""
    locks = tmp_path / "locks"
    taken = hold(lock_path(locks, tmp_path), "pr")
    assert taken is not None and not isinstance(taken, Holder), taken
    try:
        code = run_holder.main([], root=tmp_path, locks=locks)
    finally:
        taken.close()
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"pr holds this worktree, pid {os.getpid()} since" in out, out


def test_a_lock_whose_pid_is_gone_reads_as_stale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A held lock whose recorded pid kill(pid, 0) proves gone is read as stale, naming it."""
    locks = tmp_path / "locks"
    path = lock_path(locks, tmp_path)
    taken = hold(path, "pr")
    assert taken is not None and not isinstance(taken, Holder), taken
    gone = Holder(task="pr", pid=GONE, started_at="2026-12-08T00:00:00+00:00")
    path.write_text(gone.model_dump_json(), encoding="utf-8")
    try:
        code = run_holder.main([], root=tmp_path, locks=locks)
    finally:
        taken.close()
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"stale: pr recorded pid {GONE}, which is gone" in out, out


def test_no_lock_reads_as_free(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A worktree no run has locked reads as free."""
    code = run_holder.main([], root=tmp_path, locks=tmp_path / "locks")
    out = capsys.readouterr().out
    assert code == 0, out
    assert "free: no run holds this worktree's writer lock" in out, out
