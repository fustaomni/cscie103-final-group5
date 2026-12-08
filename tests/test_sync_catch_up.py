# tests/test_sync_catch_up.py
"""sync catches develop up by an explicit fetch and fast-forward, never by pull (F.133).

`git pull` merges whatever the branch's tracking configuration names; a develop with no
upstream, or one naming a ref the fetch did not bring in, failed sync with "no such ref was
fetched". catch_up names the remote branch it fetches and the ref it fast-forwards to.

A REAL REMOTE AND A REAL CLONE; NOTHING IS FAKED.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import sync


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=probe", "-c", "user.email=probe", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(f"{name}\n", encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


def _remote_and_clone(tmp_path: Path) -> tuple[Path, Path]:
    """An origin the author advances, and a clone whose develop tracks nothing."""
    origin = tmp_path / "origin.git"
    author = tmp_path / "author"
    clone = tmp_path / "clone"
    _git(tmp_path, "init", "-q", "--bare", "-b", "develop", str(origin))
    author.mkdir()
    _git(author, "init", "-q", "-b", "develop")
    _commit(author, "first")
    _git(author, "push", "-q", str(origin), "develop")
    _git(tmp_path, "clone", "-q", "-b", "develop", str(origin), str(clone))
    # THE FAILURE'S PRECONDITION: develop names no upstream, so a pull has nothing to merge.
    _git(clone, "branch", "--unset-upstream")
    return author, clone


def _advance(tmp_path: Path, author: Path) -> str:
    head = _commit(author, "second")
    _git(author, "push", "-q", str(tmp_path / "origin.git"), "develop")
    return head


def test_a_develop_with_no_upstream_is_fast_forwarded_to_the_remote(tmp_path: Path) -> None:
    author, clone = _remote_and_clone(tmp_path)
    head = _advance(tmp_path, author)
    sync.catch_up(clone)
    assert _git(clone, "rev-parse", "HEAD") == head


def test_a_develop_that_diverged_is_refused_never_forced(tmp_path: Path) -> None:
    author, clone = _remote_and_clone(tmp_path)
    _advance(tmp_path, author)
    local = _commit(clone, "local")
    with pytest.raises(SystemExit, match="ff-only"):
        sync.catch_up(clone)
    assert _git(clone, "rev-parse", "HEAD") == local


def _linked(tmp_path: Path, clone: Path) -> Path:
    """A linked worktree on a feature branch, while the clone itself holds develop (F.170)."""
    linked = tmp_path / "linked"
    _git(clone, "worktree", "add", "-q", "-b", "feature/probe", str(linked))
    return linked


def test_sync_from_a_linked_worktree_never_switches(tmp_path: Path) -> None:
    _author, clone = _remote_and_clone(tmp_path)
    linked = _linked(tmp_path, clone)
    where = sync.prepare(linked)
    assert where.resolve() == clone.resolve()
    assert _git(linked, "rev-parse", "--abbrev-ref", "HEAD") == "feature/probe"


def test_sync_from_a_linked_worktree_brings_develop_current(tmp_path: Path) -> None:
    author, clone = _remote_and_clone(tmp_path)
    linked = _linked(tmp_path, clone)
    head = _advance(tmp_path, author)
    sync.catch_up(sync.prepare(linked))
    assert _git(clone, "rev-parse", "HEAD") == head
