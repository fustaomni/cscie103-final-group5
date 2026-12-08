# tests/test_lock_per_target.py
"""A task that changes one worktree locks that worktree, not the whole checkout (F.144).

worktree:refresh and worktree:continue name the worktree they change by its slug. Their lock is
keyed by that slug, so two runs for different worktrees started from one checkout both run, and
a second run for the same worktree is refused as a duplicate. A task that changes the git
metadata every worktree shares keeps the one checkout-wide lock.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import run_task
from run_task import ROOT, main

FAKE_TASK = "\n".join(("import sys", "", 'print("hello")', ""))


@pytest.fixture
def launcher(tmp_path: Path) -> tuple[str, ...]:
    script = tmp_path / "fake_task.py"
    script.write_text(FAKE_TASK, encoding="utf-8")
    return (sys.executable, str(script))


def _run_while_held(
    tmp_path: Path, launcher: tuple[str, ...], held: str, task: str, slug: str
) -> int:
    """Run task for slug through the gateway while another run holds the lock keyed held."""
    ledger = tmp_path / "runs" / "ledger.jsonl"
    target = held if task in run_task.TARGETED else ""
    holder = run_task._hold(run_task.lock_path(ledger.parent / "locks", ROOT, target), held)
    assert holder is not None, "the probe could not take the lock"
    assert not isinstance(holder, run_task.Holder), f"the lock is held by {holder}"
    try:
        return main(
            [task, slug],
            ledger=ledger,
            launcher=launcher,
            declared=frozenset({task}),
            read_only=frozenset(),
            signer=None,
        )
    finally:
        holder.close()


def test_refreshes_of_different_worktrees_never_refuse_each_other(
    tmp_path: Path, launcher: tuple[str, ...]
) -> None:
    """F.144: refreshing one worktree runs while a refresh of another holds its lock."""
    held = run_task.lock_key("worktree:refresh", ("first",))
    assert _run_while_held(tmp_path, launcher, held, "worktree:refresh", "second") == 0


def test_a_second_refresh_of_the_same_worktree_is_refused(
    tmp_path: Path, launcher: tuple[str, ...]
) -> None:
    """F.144: a refresh of a worktree already being refreshed is refused as a duplicate."""
    held = run_task.lock_key("worktree:refresh", ("first",))
    assert _run_while_held(tmp_path, launcher, held, "worktree:refresh", "first") == 2


def test_a_task_that_changes_shared_git_metadata_keeps_the_checkout_lock(
    tmp_path: Path, launcher: tuple[str, ...]
) -> None:
    """F.144: worktree:add for a new slug is refused while another worktree:add runs."""
    held = run_task.lock_key("worktree:add", ("first",))
    assert _run_while_held(tmp_path, launcher, held, "worktree:add", "second") == 2
