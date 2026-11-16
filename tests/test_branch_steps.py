# tests/test_branch_steps.py
"""A branch names its plan step through the plan itself (D.373).

Every step records the branch it is built on, so a merge into that branch can name the step
without asking for it: the commit-msg hook requires a Plan-Step on every commit, merges included.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import merge_state
import plan_files
import worktree

STEPS_ON_A = SimpleNamespace(
    steps=(
        SimpleNamespace(id="E.17", branch="feature/a"),
        SimpleNamespace(id="D.2", branch=None),
        SimpleNamespace(id="E.18", branch="feature/a"),
    )
)


def _recording(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The proof's own plan, and every root it was loaded from."""
    seen: list[Path] = []

    def load(root: Path) -> tuple[SimpleNamespace, None, None]:
        seen.append(root)
        return (STEPS_ON_A, None, None)

    monkeypatch.setattr(plan_files, "load", load)
    return seen


def test_a_branch_names_the_step_whose_branch_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.373: the step whose recorded branch it is, and only that one; none for a branch none name.

    THE PROOF'S OWN PLAN, NOT THIS REPOSITORY'S: a generated project runs this suite on its plan.
    """
    plan = SimpleNamespace(
        steps=(
            SimpleNamespace(id="D.1", branch="feature/a"),
            SimpleNamespace(id="D.2", branch=None),
            SimpleNamespace(id="D.3", branch="feature/b"),
        )
    )
    monkeypatch.setattr(plan_files, "load", lambda root: (plan, None, None))
    assert plan_files.branch_steps("feature/a") == ("D.1",)
    assert plan_files.branch_steps("feature/c") == ()


def test_a_merge_message_names_every_step_of_its_branch() -> None:
    """D.458: a merge serves the whole branch, so it names each step built on it."""
    message = plan_files.merge_message("feature/a", ("E.17", "E.18"))
    assert message.splitlines()[-2:] == ["Plan-Step: E.17", "Plan-Step: E.18"]


def test_a_refresh_names_the_steps_its_worktrees_own_plan_builds_on_the_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D.458: refresh reads the worktree's plan, where a branch's steps are planned first."""
    seen = _recording(monkeypatch)
    assert worktree.merge_steps(tmp_path, "a") == ("E.17", "E.18")
    assert seen == [tmp_path]


def test_a_continue_names_the_steps_its_worktrees_own_plan_builds_on_the_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D.458: continue reads the same plan refresh does, for the merge it concludes."""
    seen = _recording(monkeypatch)
    assert merge_state.merge_steps(tmp_path, "a") == ("E.17", "E.18")
    assert seen == [tmp_path]


def test_a_branch_no_step_names_is_refused_before_any_merge(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D.458: with no step to name, no merge commit could pass commit-msg, so none starts."""
    _recording(monkeypatch)
    with pytest.raises(SystemExit):
        worktree.merge_steps(tmp_path, "c")
