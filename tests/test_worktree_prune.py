# tests/test_worktree_prune.py
"""worktree:prune removes registrations whose directories are gone, explicitly (D.506).

D.442 made every observer report a worktree git marks prunable, and kept pruning a separate,
explicit step, since an observer that prunes can drop a live worktree's entry. That step was
never built, so a gate run's vanished worktree stayed registered. This task proposes only what
git marks prunable and not locked, and prunes nothing without --yes, as branches:prune (D.11).
The inventory and the pruner are injected, so no proof touches git.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from worktree_prune import Inventory, Registration, main

GONE = "/vanished/gate-x/pytest-0/probe"
LIVE = "/repo-feature-live"
LOCKED = "/mnt/removable/repo-feature-locked"


class _Pruner:
    """Counts each prune asked of it, and prunes nothing."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1
        return True


def _entry(path: str, *, prunable: bool = False, locked: bool = False) -> Registration:
    return Registration(path=path, prunable=prunable, locked=locked)


def _run(
    capsys: pytest.CaptureFixture[str], entries: Sequence[Registration], args: Sequence[str]
) -> tuple[int, _Pruner, str]:
    pruner = _Pruner()
    inventory = Inventory(worktrees=tuple(entries))
    code = main(list(args), observe=lambda: inventory, prune=pruner)
    out = capsys.readouterr().out
    assert out, f"worktree:prune printed nothing and exited {code}"
    return code, pruner, str(json.loads(out)["message"])


def test_a_dry_run_lists_dangling_entries_and_removes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.506: without --yes the prunable entry is named, and nothing is pruned."""
    code, pruner, message = _run(capsys, (_entry(GONE, prunable=True), _entry(LIVE)), [])
    assert (code, pruner.calls) == (0, 0), message
    assert "would prune" in message and GONE in message and LIVE not in message, message


def test_yes_prunes_only_entries_git_marks_prunable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.506: with --yes git prunes once, and only the prunable entry is named."""
    code, pruner, message = _run(capsys, (_entry(GONE, prunable=True), _entry(LIVE)), ["--yes"])
    assert (code, pruner.calls) == (0, 1), message
    assert GONE in message and LIVE not in message, message


def test_a_live_or_locked_worktree_is_never_pruned(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.506: a live entry is never proposed, nor a locked one even when git marks it prunable."""
    entries = (_entry(LIVE), _entry(LOCKED, prunable=True, locked=True))
    code, pruner, message = _run(capsys, entries, ["--yes"])
    assert (code, pruner.calls) == (0, 0), message
    assert LIVE not in message and LOCKED not in message, message
