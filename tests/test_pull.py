# tests/test_pull.py
"""pull fast-forwards a feature branch from its upstream, and refuses anything else (D.344).

PORTED FROM cs1090a-data-science's pull (DS.29), written there after a feature branch sat 17
commits behind its own remote, unseen. Its rules, each learned from an incident, are kept:
tracked changes block a fast-forward and untracked files do not; a branch with no upstream has
nothing to fast-forward from; a branch ahead of its remote is refused rather than merged, since a
plain pull would invent a merge commit nobody asked for; it never rebases.

ADAPTED. develop and main are refused, naming sync, which also follows the lock and prunes. The
decision is the spine's, every refusal has a code, and each rule is proven here on real
repositories: a scratch bare origin, a seed clone that pushes, and mine, cloned on feature/x.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import pull
from command_outcome import CommandOutcome

IDENTITY = ["-c", "user.name=proof", "-c", "user.email=proof"]


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def _repos(tmp_path: Path) -> tuple[Path, Path]:
    """origin with develop and feature/x; seed pushes to it; mine tracks origin/feature/x."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "develop", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "--quiet", str(origin), str(seed))
    (seed / "a.txt").write_text("a\n", encoding="utf-8")
    _git(seed, "add", "--", "a.txt")
    _git(seed, "commit", "--quiet", "-m", "first")
    _git(seed, "push", "--quiet", "origin", "HEAD:refs/heads/develop")
    _git(seed, "switch", "--quiet", "-c", "feature/x")
    _git(seed, "push", "--quiet", "-u", "origin", "feature/x")
    mine = tmp_path / "mine"
    _git(tmp_path, "clone", "--quiet", "--branch", "feature/x", str(origin), str(mine))
    return seed, mine


def _advance(repo: Path, name: str) -> None:
    """One new commit on repo's feature/x, pushed."""
    (repo / name).write_text(f"{name}\n", encoding="utf-8")
    _git(repo, "add", "--", name)
    _git(repo, "commit", "--quiet", "-m", f"add {name}")
    _git(repo, "push", "--quiet", "origin", "feature/x")


def _pull(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, CommandOutcome]:
    code = pull.main(root=root)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_branch_behind_its_upstream_is_fast_forwarded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The one change pull ever makes: HEAD moves to its upstream, and the work lands on disk."""
    seed, mine = _repos(tmp_path)
    _advance(seed, "b.txt")
    code, outcome = _pull(mine, capsys)
    assert code == 0, outcome
    assert outcome.code == "fast_forwarded", outcome
    assert _git(mine, "rev-parse", "HEAD") == _git(seed, "rev-parse", "HEAD")
    assert (mine / "b.txt").is_file()


def test_a_diverged_branch_is_refused_and_not_moved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Commits on both sides: refused, never merged, HEAD exactly where it was."""
    seed, mine = _repos(tmp_path)
    _advance(seed, "b.txt")
    (mine / "c.txt").write_text("c\n", encoding="utf-8")
    _git(mine, "add", "--", "c.txt")
    _git(mine, "commit", "--quiet", "-m", "local")
    before = _git(mine, "rev-parse", "HEAD")
    code, outcome = _pull(mine, capsys)
    assert code == 2, outcome
    assert "ERR_PULL_DIVERGED" in outcome.message, outcome
    assert _git(mine, "rev-parse", "HEAD") == before


def test_tracked_changes_are_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A fast-forward moves the working tree, so a modified tracked file stops it."""
    seed, mine = _repos(tmp_path)
    _advance(seed, "b.txt")
    (mine / "a.txt").write_text("edited\n", encoding="utf-8")
    before = _git(mine, "rev-parse", "HEAD")
    code, outcome = _pull(mine, capsys)
    assert code == 2, outcome
    assert "ERR_PULL_DIRTY" in outcome.message, outcome
    assert _git(mine, "rev-parse", "HEAD") == before


def test_an_untracked_file_does_not_block_a_fast_forward(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Upstream's own lesson: an untracked file never made a fast-forward unsafe."""
    seed, mine = _repos(tmp_path)
    _advance(seed, "b.txt")
    (mine / "notes.txt").write_text("mine\n", encoding="utf-8")
    code, outcome = _pull(mine, capsys)
    assert code == 0, outcome
    assert (mine / "b.txt").is_file()
    assert (mine / "notes.txt").is_file()


def test_a_branch_with_no_upstream_is_refused_naming_pr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing to fast-forward from: the refusal says how to publish the branch."""
    _, mine = _repos(tmp_path)
    _git(mine, "switch", "--quiet", "-c", "feature/local")
    code, outcome = _pull(mine, capsys)
    assert code == 2, outcome
    assert "ERR_PULL_NO_UPSTREAM" in outcome.message, outcome
    assert "pr" in outcome.message, outcome


def test_a_protected_branch_is_left_to_sync(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """develop and main are sync's, which also follows the lock and prunes."""
    _, mine = _repos(tmp_path)
    _git(mine, "switch", "--quiet", "develop")
    code, outcome = _pull(mine, capsys)
    assert code == 2, outcome
    assert "ERR_PULL_PROTECTED" in outcome.message, outcome
    assert "sync" in outcome.message, outcome


def test_a_level_branch_succeeds_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Already current is an answer, and HEAD stays where it is."""
    _, mine = _repos(tmp_path)
    before = _git(mine, "rev-parse", "HEAD")
    code, outcome = _pull(mine, capsys)
    assert code == 0, outcome
    assert outcome.code == "already_level", outcome
    assert _git(mine, "rev-parse", "HEAD") == before
