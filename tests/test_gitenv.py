# tests/test_gitenv.py
"""gitenv.scrubbed_env scrubs a caller's base environment too (D.296, from cs1090a-recsys A.214).

A caller that has already cleaned an environment for another reason passes it as base, and
git's routing variables are still removed by the one module that owns what a git child process
inherits. The hub's index (D.241) still names a temporary index file beside it.
"""

from __future__ import annotations

import inspect
import subprocess
import threading
from pathlib import Path

import pytest

import gitenv

# LONGER THAN GIT'S DEFAULTS (D.651): 100 ms for one reference, 1 s for packed-refs.
HELD_FOR = 1.5
IDENTITY = {
    "GIT_AUTHOR_NAME": "proof",
    "GIT_AUTHOR_EMAIL": "proof@example.invalid",
    "GIT_COMMITTER_NAME": "proof",
    "GIT_COMMITTER_EMAIL": "proof@example.invalid",
}


def _repository(tmp_path: Path) -> tuple[Path, str]:
    """A files-backend repository with one commit, made without hooks or a checkout."""
    repo = tmp_path / "repo"
    gitenv.git("init", "-q", "--ref-format=files", str(repo), cwd=tmp_path)
    tree = gitenv.git("mktree", cwd=repo, stdin="").stdout.strip()
    sha = gitenv.git("commit-tree", tree, "-m", "seed", cwd=repo, extra_env=IDENTITY)
    return repo, sha.stdout.strip()


def _held(lock: Path) -> threading.Timer:
    """A lock file another process holds, released after HELD_FOR seconds."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("")
    timer = threading.Timer(HELD_FOR, lock.unlink)
    timer.start()
    return timer


def test_a_held_reference_lock_is_waited_for(tmp_path: Path) -> None:
    """D.651: a ref another worktree is updating is waited for, not refused as cannot lock ref."""
    repo, sha = _repository(tmp_path)
    timer = _held(repo / ".git" / "refs" / "heads" / "held.lock")
    updated = gitenv.git("update-ref", "refs/heads/held", sha, cwd=repo)
    timer.join()
    assert updated.returncode == 0, updated.stderr


def test_a_held_packed_refs_lock_is_waited_for(tmp_path: Path) -> None:
    """D.651: a prune rewriting packed-refs is waited for by a deletion that must rewrite it too."""
    repo, sha = _repository(tmp_path)
    gitenv.git("update-ref", "refs/heads/packed", sha, cwd=repo)
    gitenv.git("pack-refs", "--all", cwd=repo)
    timer = _held(repo / ".git" / "packed-refs.lock")
    deleted = gitenv.git("update-ref", "-d", "refs/heads/packed", cwd=repo)
    timer.join()
    assert deleted.returncode == 0, deleted.stderr


def test_a_base_environment_is_scrubbed_of_routing_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The base comes back without GIT_DIR and GIT_WORK_TREE; its other keys and itself stay."""
    assert "base" in inspect.signature(gitenv.scrubbed_env).parameters, "no base keyword"
    monkeypatch.setenv("GIT_DIR", "/ambient/.git")
    base = {"GIT_DIR": "/somewhere/.git", "GIT_WORK_TREE": "/somewhere", "KEEP": "1"}
    scrubbed = gitenv.scrubbed_env(base=base)
    assert scrubbed.get("KEEP") == "1", scrubbed
    assert "GIT_DIR" not in scrubbed, scrubbed
    assert "GIT_WORK_TREE" not in scrubbed, scrubbed
    assert base["GIT_DIR"] == "/somewhere/.git", "the base itself was changed"


def test_an_index_is_still_named_beside_a_base(tmp_path: Path) -> None:
    """index sets GIT_INDEX_FILE after the scrub, whatever the base carried."""
    assert "base" in inspect.signature(gitenv.scrubbed_env).parameters, "no base keyword"
    index = tmp_path / "one.index"
    scrubbed = gitenv.scrubbed_env(index, base={"GIT_INDEX_FILE": "/other.index"})
    assert scrubbed.get("GIT_INDEX_FILE") == str(index), scrubbed


def _answering(monkeypatch: pytest.MonkeyPatch, *stderrs: str) -> list[tuple[str, ...]]:
    """git answers each call in turn: an empty stderr succeeds, any other fails with it."""
    calls: list[tuple[str, ...]] = []

    def once(
        args: tuple[str, ...],
        cwd: object,
        index: object,
        extra_env: object,
        stdin: object,
        errors: object,
    ) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        said = stderrs[len(calls) - 1]
        return subprocess.CompletedProcess(["git", *args], 1 if said else 0, "", said)

    monkeypatch.setattr(gitenv, "_once", once)
    return calls


def test_a_fetch_that_loses_the_ref_race_is_retried_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.120: a fetch refused because another worktree moved the ref is run once more."""
    moved = "error: cannot lock ref 'refs/remotes/origin/develop': is at 1a but expected 2b"
    calls = _answering(monkeypatch, moved, "")
    fetched = gitenv.git("fetch", "origin", cwd=".")
    assert fetched.returncode == 0, fetched.stderr
    assert calls == [("fetch", "origin"), ("fetch", "origin")], calls


def test_a_fetch_failing_for_another_reason_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.120: only the ref race is retried; any other failure is returned as git gave it."""
    calls = _answering(monkeypatch, "fatal: unable to access the remote", "")
    fetched = gitenv.git("fetch", "origin", cwd=".")
    assert fetched.returncode != 0, fetched.stderr
    assert calls == [("fetch", "origin")], calls
