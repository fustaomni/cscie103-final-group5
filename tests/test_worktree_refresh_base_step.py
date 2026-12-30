# tests/test_worktree_refresh_base_step.py
"""F.280: worktree:refresh brings develop into a branch whose own plan predates its step.

When the worktree's plan builds no step on its branch, the merge commit names each step
origin/develop's plan builds on it; the refresh is refused only when neither plan does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import worktree
import worktree_request

pytestmark = pytest.mark.develop_observed

SLUG = "daily-schedule-unpaused"


def _branch_plan_names_none(monkeypatch: pytest.MonkeyPatch, develop: tuple[str, ...]) -> None:
    """The worktree's own plan names no step on the branch; develop's names `develop`."""
    monkeypatch.setattr(worktree, "branch_steps", lambda branch, path: ())
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    monkeypatch.setattr(worktree_request, "develop_steps", lambda branch, root: develop)


def test_a_branch_whose_plan_predates_its_step_is_refreshed_by_the_base_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _branch_plan_names_none(monkeypatch, ("F.276",))
    assert worktree.merge_steps(tmp_path, SLUG) == ("F.276",)


def test_a_branch_no_plan_builds_on_is_still_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _branch_plan_names_none(monkeypatch, ())
    with pytest.raises(SystemExit, match="no plan step"):
        worktree.merge_steps(tmp_path, SLUG)
