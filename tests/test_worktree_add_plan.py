# tests/test_worktree_add_plan.py
"""F.279: a new step opens its own lane in one recorded task (ported from the hub's D.727).

worktree:add <slug> --plan <spec> judges the step the spec plans on feature/<slug>, cuts the
worktree, adds the step there with plan:add and only then claims the branch; a spec planning no
step on that branch is refused before anything is cut.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree
import worktree_request


def _spec(tmp_path: Path, branch: str) -> Path:
    """A plan:add spec planning one probe step on `branch`."""
    spec = tmp_path / "plan.toml"
    lines = (
        "[[steps]]",
        'id = "F.999"',
        'title = "A probe step planned with its worktree '
        '(owner data-engineer-platform, backup data-engineer-ingestion)"',
        'thread = "F"',
        f'branch = "{branch}"',
        'done_when = [{ kind = "proof", test = "tests/test_probe.py::test_probe" }]',
        "",
        "[trace]",
        'source = "TEAM"',
        'ref = "probe"',
        'text = "probe"',
        "",
    )
    spec.write_text("\n".join(lines), encoding="utf-8")
    return spec


def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, calls: list[str]) -> None:
    """Every git, setup, plan and claim step replaced by a recorder, so nothing real is touched."""
    unheld = subprocess.CompletedProcess(["git"], 0, "", "")

    def cut(root: Path, path: Path, branch: str, base: str | None) -> str:
        calls.append("cut")
        return "origin/develop"

    def plan_in(path: Path, named: Path) -> int:
        calls.append(named.name)
        return 0

    def claim(path: Path, branch: str) -> None:
        calls.append("claim")

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / "worktree")
    monkeypatch.setattr(worktree, "git_run", lambda *args, **kwargs: unheld)
    monkeypatch.setattr(worktree, "_local", lambda branch: False)
    monkeypatch.setattr(worktree, "cut", cut)
    monkeypatch.setattr(worktree, "provision", lambda path: ([], True))
    monkeypatch.setattr(worktree, "plan_in", plan_in)
    monkeypatch.setattr(worktree, "claim", claim)
    monkeypatch.setattr(worktree_request, "develop_steps", lambda branch, root=None: ())


def test_a_spec_planning_this_branch_opens_its_lane(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The step is judged from the spec, the worktree cut, the step added there, then claimed."""
    calls: list[str] = []
    _isolated(monkeypatch, tmp_path, calls)
    assert worktree.cmd_add("probe-slug", None, _spec(tmp_path, "feature/probe-slug")) == 0
    assert calls == ["cut", "plan.toml", "claim"], calls


def test_a_spec_planning_another_branch_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A spec for another branch is refused before anything is cut, planned or claimed."""
    calls: list[str] = []
    _isolated(monkeypatch, tmp_path, calls)
    with pytest.raises(SystemExit, match="plans no step"):
        worktree.cmd_add("probe-slug", None, _spec(tmp_path, "feature/another-branch"))
    assert calls == [], calls
