# tests/test_merge_abort.py
"""merge:abort abandons a held merge and moves nothing it does not own (D.361).

Ported from cs1090a-recsys's merge:abort (cmd_abort). A refresh merges and never rebases
(D.298), so a held merge is the one state a worktree can need abandoning: git merge --abort
discards the uncommitted result and, as git's own t7609 asserts, leaves HEAD where it was. That
is proven here per run, against the never-rewrite-lineage rule: HEAD, the branch and the commits
its reflog names are unchanged. Nothing held is refused, and so is a rebase in progress, which no
repository here produces; the proof stages git's own rebase-merge marker rather than running one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from merge_state import conflicts


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner."""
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


def _repo(tmp_path: Path) -> Path:
    """One commit on main, then a feature branch; a repo-local identity, never a guessed one."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "merge.conflictStyle", "merge")
    _git(tmp_path, "config", "user.useConfigOnly", "true")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    (tmp_path / "f.txt").write_text("line1\nshared\nline3\n", encoding="utf-8")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    return tmp_path


def _held(tmp_path: Path) -> Path:
    """main and feature change the same line; main is merged into feature and stops."""
    repo = _repo(tmp_path)
    (repo / "f.txt").write_text("line1\nfeature\nline3\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "feature change")
    _git(repo, "switch", "-q", "main")
    (repo / "f.txt").write_text("line1\nmain\nline3\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "main change")
    _git(repo, "switch", "-q", "feature")
    _git(repo, "merge", "main", check=False)
    return repo


def _pointers(repo: Path) -> tuple[str, str, frozenset[str]]:
    """HEAD's commit, the branch's commit, and every commit the branch's reflog names."""
    head = _git(repo, "rev-parse", "HEAD")
    branch = _git(repo, "rev-parse", "refs/heads/feature")
    named = _git(repo, "reflog", "show", "--format=%H", "refs/heads/feature").split()
    return head, branch, frozenset(named)


def test_a_held_merge_is_abandoned_with_head_branch_and_reflog_unmoved(tmp_path: Path) -> None:
    """D.361: the merge is gone, the tree is clean, and no pointer moved."""
    from merge_state import abort_merge

    repo = _held(tmp_path)
    assert conflicts(repo).operation == "merge"
    before = _pointers(repo)
    result = abort_merge(repo)
    assert result.outcome == "aborted", result.message
    assert conflicts(repo).operation == "none"
    assert _git(repo, "status", "--porcelain") == ""
    assert _pointers(repo) == before


def test_nothing_held_is_refused(tmp_path: Path) -> None:
    """D.361: with no merge in progress there is nothing to abandon, and that is no success."""
    from merge_state import abort_merge

    repo = _repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")
    assert abort_merge(repo).outcome == "refused"
    assert _git(repo, "rev-parse", "HEAD") == head


def test_a_rebase_in_progress_is_refused_untouched(tmp_path: Path) -> None:
    """D.361: a rebase is never managed, only refused, and its state is left as found."""
    from merge_state import abort_merge

    repo = _repo(tmp_path)
    marker = repo / _git(repo, "rev-parse", "--git-path", "rebase-merge")
    marker.mkdir()
    head = _git(repo, "rev-parse", "HEAD")
    assert conflicts(repo).operation == "rebase"
    assert abort_merge(repo).outcome == "refused"
    assert marker.is_dir()
    assert _git(repo, "rev-parse", "HEAD") == head
