# tests/test_commit_index.py
"""commit leaves the index equal to the commit it made, and only named paths in it (F.150).

A pathspec commit is built in a temporary index, so a pre-commit hook that re-stages a file it
reformatted (lefthook's stage_fixed) changed the commit but not the real index, and the worktree
read MM afterwards. The first proof runs real git with such a hook; the other two script the
index reads, since a path staged between the add and the commit cannot be raced reliably.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from commit import execute_commit

BRANCH = "feature/scratch"
MESSAGE = "chore(scratch): named only"
UPPERCASE = (
    "#!/bin/sh\ntr a-z A-Z < named.txt > named.up && mv named.up named.txt\ngit add named.txt\n"
)


def _git(repo: Path, *argv: str) -> str:
    done = subprocess.run(["git", *argv], cwd=repo, capture_output=True, text=True, check=True)
    return done.stdout


def _runner(repo: Path) -> Callable[[list[str]], tuple[int, str]]:
    """The real boundary as run_git reports it: stdout on success, stderr on failure."""

    def run(argv: list[str]) -> tuple[int, str]:
        done = subprocess.run(["git", *argv], cwd=repo, capture_output=True, text=True, check=False)
        return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()

    return run


def _hooked(tmp_path: Path) -> Path:
    """named.txt committed with no hooks, then edited, under a pre-commit hook that rewrites it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text(UPPERCASE, encoding="utf-8")
    hook.chmod(0o755)
    for argv in (
        ["init", "-q", "-b", BRANCH],
        ["config", "user.name", "zqx"],
        ["config", "user.email", "zqx"],
        ["config", "commit.gpgsign", "false"],
        ["config", "core.hooksPath", str(repo / ".no-hooks")],
    ):
        _git(repo, *argv)
    (repo / "named.txt").write_text("first\n", encoding="utf-8")
    _git(repo, "add", "named.txt")
    _git(repo, "commit", "-q", "-m", "chore(scratch): add")
    _git(repo, "config", "core.hooksPath", str(hooks))
    (repo / "named.txt").write_text("second\n", encoding="utf-8")
    return repo


class _Scripted:
    """Answers the two index reads from a script, MERGE_HEAD as absent, the rest as success."""

    def __init__(self, cached: list[str], left: str = "") -> None:
        self.cached = cached
        self.left = left
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(list(argv))
        if argv == ["diff", "--cached", "--name-only", "-z"]:
            return 0, self.cached.pop(0)
        if argv[:5] == ["diff", "--cached", "--name-only", "-z", "HEAD"]:
            return 0, self.left
        # git exits 1 here while anything is staged (D.508), and every script here stages a path.
        if argv == ["diff", "--cached", "--quiet"]:
            return 1, ""
        if argv[:2] == ["rev-parse", "-q"]:
            return 1, ""
        return 0, ""


def test_a_hook_that_restages_a_named_path_leaves_the_index_equal_to_the_commit(
    tmp_path: Path,
) -> None:
    """F.150: what a pre-commit hook re-stages reaches the commit and the index alike."""
    repo = _hooked(tmp_path)
    outcome = execute_commit(BRANCH, MESSAGE, ("named.txt",), git=_runner(repo), root=repo)
    assert (outcome.outcome, outcome.code) == ("success", "committed"), outcome
    assert _git(repo, "show", "HEAD:named.txt") == "SECOND\n"
    assert _git(repo, "status", "--porcelain") == ""


def test_a_path_staged_after_staging_is_refused_and_nothing_is_committed(
    tmp_path: Path,
) -> None:
    """F.150: with no pathspec, a path someone else staged meanwhile is refused by name."""
    (tmp_path / "named.txt").write_text("named\n", encoding="utf-8")
    git = _Scripted(cached=["", "named.txt\0stray.txt\0"])
    outcome = execute_commit(BRANCH, MESSAGE, ("named.txt",), git=git, root=tmp_path)
    assert (outcome.outcome, outcome.code) == ("refused", "staged_unnamed_late"), outcome
    assert outcome.data["unnamed"] == ["stray.txt"], outcome
    assert [call for call in git.calls if call[:1] == ["commit"]] == [], git.calls


def test_an_index_left_behind_the_commit_is_a_failure_not_a_success(tmp_path: Path) -> None:
    """F.150: a commit whose index still differs from it at a named path is not reported done."""
    (tmp_path / "named.txt").write_text("named\n", encoding="utf-8")
    git = _Scripted(cached=["", "named.txt\0"], left="named.txt\0")
    outcome = execute_commit(BRANCH, MESSAGE, ("named.txt",), git=git, root=tmp_path)
    assert (outcome.outcome, outcome.code) == ("failed", "index_stale"), outcome
    assert outcome.data["stale"] == ["named.txt"], outcome
