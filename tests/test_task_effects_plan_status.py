# tests/test_task_effects_plan_status.py
"""plan:status takes no writer lock (F.195): it reads git refs and gh's merged pull requests only.

THE DECLARATION IS WHAT THE GATEWAY READS: run_task gives the writer lock to every task that
contracts/task-effects.toml does not declare read-only, so this proof reads it the same way.
"""

from pathlib import Path

from run_task import read_only_tasks

ROOT = Path(__file__).resolve().parent.parent


def test_plan_status_is_declared_read_only() -> None:
    """F.195: plan:status never holds the lock that a mutating task in the same worktree needs."""
    assert "plan:status" in read_only_tasks(ROOT)
