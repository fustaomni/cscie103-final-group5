# tests/test_worktree_add_fetch_first.py
"""F.281: worktree:add judges a branch against the develop origin holds now.

The plan is fetched, then read at refs/remotes/origin/develop, so a step develop planned after
this clone's last fetch serves the branch even while the checkout's own plan files predate it; a
fetch that fails is refused before any request is judged.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree
import worktree_request
from gitenv import git

pytestmark = pytest.mark.develop_observed

ROOT = Path(__file__).resolve().parent.parent
BRANCH = "feature/worktree-add-plan"
COMMIT = (
    "-c",
    "user.name=probe",
    "-c",
    "user.email=probe@example.invalid",
    "-c",
    "commit.gpgsign=false",
)


def _develop_only(tmp_path: Path) -> Path:
    """A repository whose origin/develop holds the plan; its HEAD and working tree hold none."""
    repo = tmp_path / "repo"
    (repo / "context").mkdir(parents=True)
    plan = (ROOT / "context" / "plan.toml").read_text(encoding="utf-8")
    (repo / "context" / "plan.toml").write_text(plan, encoding="utf-8")
    assert git("init", "--quiet", cwd=repo).returncode == 0
    assert git("add", "context/plan.toml", cwd=repo).returncode == 0
    made = git(*COMMIT, "commit", "-q", "--no-verify", "-m", "plan", cwd=repo)
    assert made.returncode == 0, made.stderr
    head = git("rev-parse", "HEAD", cwd=repo).stdout.strip()
    assert git("update-ref", worktree_request.DEVELOP, head, cwd=repo).returncode == 0
    assert git("rm", "-q", "context/plan.toml", cwd=repo).returncode == 0
    gone = git(*COMMIT, "commit", "-q", "--no-verify", "-m", "gone", cwd=repo)
    assert gone.returncode == 0, gone.stderr
    return repo


def test_a_step_develop_planned_after_the_last_fetch_opens_its_lane(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The step is read at origin/develop, and the request it serves proceeds to the cut."""
    developed = worktree_request.develop_steps(BRANCH, _develop_only(tmp_path))
    assert developed is not None and "F.279" in developed, developed
    calls: list[str] = []
    fetched = subprocess.CompletedProcess(["git"], 0, "", "")

    def cut(root: Path, path: Path, branch: str, base: str | None) -> str:
        calls.append("cut")
        return "origin/develop"

    monkeypatch.setattr(worktree_request, "develop_steps", lambda branch, root=ROOT: ("F.999",))
    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / "worktree")
    monkeypatch.setattr(worktree, "git_run", lambda *args, **kwargs: fetched)
    monkeypatch.setattr(worktree, "_local", lambda branch: False)
    monkeypatch.setattr(worktree, "cut", cut)
    monkeypatch.setattr(worktree, "provision", lambda path: ([], True))
    monkeypatch.setattr(worktree, "claim", lambda path, branch: calls.append("claim"))
    assert worktree.cmd_add("probe-slug") == 0
    assert calls == ["cut", "claim"], calls


def test_a_failed_fetch_is_refused_before_the_plan_is_judged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No request is observed, and nothing is cut, when the fetch of origin fails."""
    judged: list[str] = []
    failed = subprocess.CompletedProcess(["git"], 128, "", "fatal: unable to access origin")
    monkeypatch.setattr(worktree, "git_run", lambda *args, **kwargs: failed)
    monkeypatch.setattr(worktree_request, "observe", lambda slug, **kwargs: judged.append(slug))
    with pytest.raises(SystemExit, match="git fetch origin failed"):
        worktree.cmd_add("probe-slug")
    assert judged == [], judged
