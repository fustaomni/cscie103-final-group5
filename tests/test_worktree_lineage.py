# tests/test_worktree_lineage.py
"""A worktree is brought current by a merge, and its lineage is never rewritten (D.298).

WHY: a rebase replaces every commit of a branch with a new one, so a branch already pushed
would have to be forced, and every worktree, CI run and trailer naming the old commits would
point at nothing. A merge keeps each commit and records the integration as one more.

REAL REPOSITORIES, BUILT LOCALLY: an upstream on develop and a clone of it, so origin exists
and fetch runs exactly as refresh runs it. C.20's isolation keeps these git calls off this one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from merge_state import conflicts, continue_merge
from worktree import refresh


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner: the tests must not depend on the user's."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=check,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _identity(repo: Path) -> None:
    _git(repo, "config", "user.useConfigOnly", "true")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "merge.conflictStyle", "merge")


def _cloned(tmp_path: Path, upstream_file: str) -> tuple[Path, str]:
    """A clone on feature with one commit, after develop moved upstream; and that commit."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _git(upstream, "init", "-q", "-b", "develop")
    _identity(upstream)
    (upstream / "f.txt").write_text("line1\nshared\nline3\n", encoding="utf-8")
    _git(upstream, "add", "f.txt")
    _git(upstream, "commit", "-q", "-m", "base")
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(upstream), str(work))
    _identity(work)
    _git(work, "switch", "-q", "-c", "feature/x")
    (work / "f.txt").write_text("line1\nfeature\nline3\n", encoding="utf-8")
    _git(work, "commit", "-q", "-am", "feature change")
    started = _git(work, "rev-parse", "HEAD")
    (upstream / upstream_file).write_text("line1\ndevelop\nline3\n", encoding="utf-8")
    _git(upstream, "add", upstream_file)
    _git(upstream, "commit", "-q", "-m", "develop change")
    return work, started


def _parents(repo: Path) -> int:
    return len(_git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) - 1


def _contains(repo: Path, commit: str) -> bool:
    found = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, "HEAD"],
        cwd=repo,
        check=False,
        capture_output=True,
    )
    return found.returncode == 0


def test_a_refresh_merges_and_keeps_every_commit_of_the_branch(tmp_path: Path) -> None:
    work, started = _cloned(tmp_path, "other.txt")
    refresh(work, "x", ("D.999",))
    assert _contains(work, started), "the branch's own commit was replaced"
    assert _contains(work, _git(work, "rev-parse", "origin/develop"))
    assert _parents(work) == 2, "the refresh did not record a merge commit"


def test_a_stopped_refresh_merge_is_concluded_by_its_merge_commit(tmp_path: Path) -> None:
    work, started = _cloned(tmp_path, "f.txt")
    with pytest.raises(SystemExit) as stopped:
        refresh(work, "x", ("D.999",))
    assert "worktree:continue x" in str(stopped.value), stopped.value
    assert "rebase" not in str(stopped.value), stopped.value
    assert conflicts(work).operation == "merge"
    (work / "f.txt").write_text("line1\nboth\nline3\n", encoding="utf-8")
    result = continue_merge(work, ("D.999",))
    assert (result.outcome, conflicts(work).operation) == ("finished", "none"), result.message
    assert _parents(work) == 2
    assert _contains(work, started), "the branch's own commit was replaced"


def test_a_concluded_merge_keeps_every_commit_of_the_branch(tmp_path: Path) -> None:
    """D.294: worktree:continue concludes by a merge commit holding both lines of history."""
    work, started = _cloned(tmp_path, "f.txt")
    _git(work, "fetch", "-q", "origin")
    _git(work, "merge", "origin/develop", check=False)
    assert conflicts(work).operation == "merge"
    (work / "f.txt").write_text("line1\nboth\nline3\n", encoding="utf-8")
    assert continue_merge(work, ("D.999",)).outcome == "finished"
    assert _contains(work, started), "the branch's own commit was replaced"
    assert _contains(work, _git(work, "rev-parse", "origin/develop"))
    assert _parents(work) == 2, "the conclusion did not record a merge commit"


def test_a_refresh_merge_names_its_plan_step(tmp_path: Path) -> None:
    """D.373: the merge commit carries Plan-Step, so the commit-msg hook never holds a refresh."""
    work, _ = _cloned(tmp_path, "other.txt")
    refresh(work, "x", ("D.999",))
    assert "Plan-Step: D.999" in _git(work, "log", "-1", "--format=%B")
