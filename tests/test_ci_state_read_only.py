# tests/test_ci_state_read_only.py
"""F.168: ci:state is declared read-only, so it takes no worktree lock and runs while pr holds one.

The gateway decides a task's effect from contracts/task-effects.toml alone (D.149): a task not in
read_only is mutating and is refused while another run holds its lock. ci:state only reads GitHub,
as pr:logs does, so it is declared beside it.
"""

from __future__ import annotations

from pathlib import Path

import run_task
from nonvacuous import nonempty
from run_task import lock_key, lock_path, main, read_only_tasks

ROOT = Path(__file__).resolve().parent.parent


def test_ci_state_is_declared_read_only() -> None:
    reads = read_only_tasks(ROOT)
    assert "pr:logs" in reads, "the declaration lost the read ci:state is declared beside"
    assert "ci:state" in reads, "ci:state is not declared read-only, so it takes a lock"


def test_ci_state_runs_while_a_mutating_task_holds_the_worktree(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    locks = tmp_path / "locks"
    held = ("pr", "ci:state")
    holders = [run_task._hold(lock_path(locks, ROOT, lock_key(task, ()))) for task in held]
    taken = all(holder is not None for holder in nonempty(holders))
    assert taken, "the worktree's locks could not be taken"
    try:
        code = main(
            ["ci:state"],
            ledger=ledger,
            launcher=("true",),
            declared=frozenset({"ci:state", "pr"}),
            read_only=read_only_tasks(ROOT),
        )
    finally:
        for holder in holders:
            if holder is not None:
                holder.close()
    assert code == 0, "ci:state was refused while pr held the worktree"
