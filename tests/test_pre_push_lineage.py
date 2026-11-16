# tests/test_pre_push_lineage.py
"""The pre-push hook refuses a ref update that is not a fast-forward (D.301).

WHY: a rewrite made by hand, outside every governed task, still has to leave this machine by a
push. git hands the pre-push hook one line per ref: local ref, local sha, remote ref, remote sha.
An update is a fast-forward when the remote sha is an ancestor of the local one, and a new branch
or a deletion replaces no commit. Anything else replaces commits others already hold, so it is
refused; a remote sha this clone cannot see is refused as unknown, never assumed safe.

REAL REPOSITORIES, BUILT LOCALLY: C.20's isolation keeps these git calls off this one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from push_lineage import judge

ZERO = "0" * 40
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, str, str, str]:
    """A base commit, a child of it, and a sibling sharing the base but not the child."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "child")
    child = _git(tmp_path, "rev-parse", "HEAD")
    sibling = _git(tmp_path, "commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "sibling")
    return tmp_path, base, child, sibling


def _line(local: str, remote: str) -> str:
    return f"refs/heads/x {local} refs/heads/x {remote}"


def test_a_push_that_is_not_a_fast_forward_is_refused(tmp_path: Path) -> None:
    repo, _, child, sibling = _repo(tmp_path)
    decision = judge(repo, [_line(sibling, child)])
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_PUSH_NOT_FAST_FORWARD", decision


def test_a_fast_forward_a_new_branch_and_a_deletion_are_accepted(tmp_path: Path) -> None:
    repo, base, child, _ = _repo(tmp_path)
    lines = [_line(child, base), _line(child, ZERO), _line(ZERO, child)]
    decision = judge(repo, lines)
    assert decision.action == "proceed", decision


def test_a_remote_commit_this_clone_cannot_see_is_refused(tmp_path: Path) -> None:
    repo, _, child, _ = _repo(tmp_path)
    decision = judge(repo, [_line(child, "f" * 40)])
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_PUSH_ANCESTRY_UNKNOWN", decision
