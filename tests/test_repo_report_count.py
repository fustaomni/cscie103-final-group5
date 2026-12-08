# tests/test_repo_report_count.py
"""repo:state refuses a git rev-list that failed, naming the worktree (F.179).

git's exit code is read before its output: a rev-list that failed prints nothing a count can be
read from, and int() over it raises a ValueError naming neither the worktree, the revisions nor
git's own reason. git is replaced by a runner the proof scripts, so no proof depends on a real
repository's refs.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import repo_report
from library_errors import ToolFailedError

FATAL = "fatal: cannot lock ref 'refs/remotes/origin/develop': Unable to create lock"
REVISIONS = "origin/develop..HEAD"

Git = Callable[..., subprocess.CompletedProcess[str]]


def _answering(code: int, stdout: str, stderr: str) -> Git:
    def git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(("git", *args, str(cwd)), code, stdout, stderr)

    return git


@pytest.mark.parametrize("printed", ["", "0\n"])
def test_a_failed_rev_list_is_refused_naming_the_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, printed: str
) -> None:
    """A rev-list that exited non-zero is refused whatever it printed, naming where and why."""
    monkeypatch.setattr(repo_report, "git", _answering(128, printed, FATAL))
    with pytest.raises(ToolFailedError) as refused:
        repo_report._count(tmp_path, REVISIONS)
    said = str(refused.value)
    assert str(tmp_path) in said, said
    assert REVISIONS in said, said
    assert FATAL in said, said


def test_a_counted_worktree_reports_its_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rev-list that exited zero with a count is that count."""
    monkeypatch.setattr(repo_report, "git", _answering(0, "3\n", ""))
    assert repo_report._count(tmp_path, "HEAD..origin/develop") == 3
