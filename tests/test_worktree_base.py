# tests/test_worktree_base.py
"""worktree:add cuts a feature branch from a named base (D.304).

WHY: a fix to unmerged work can only be built on that work. When D.298's merge commit was found
to name no plan step, the code to fix existed only on feature/no-lineage-rewrite, and worktree:add
could cut a branch from origin/develop alone, so the fix could not be stacked through the
governed path. A base is a published feature branch; develop stays the default and is never
named, and main is never a base.

REAL REPOSITORIES, BUILT LOCALLY: an upstream with develop and feature/x, and a clone of it, so
origin/develop and origin/feature/x exist exactly as they do on GitHub.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from worktree import cut

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner: the tests must not depend on the user's."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _cloned(tmp_path: Path) -> tuple[Path, str, str]:
    """A clone whose origin holds develop and feature/x, one commit ahead; the two commits."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _git(upstream, "init", "-q", "-b", "develop")
    _git(upstream, "commit", "-q", "--allow-empty", "-m", "base")
    develop = _git(upstream, "rev-parse", "HEAD")
    _git(upstream, "switch", "-q", "-c", "feature/x")
    _git(upstream, "commit", "-q", "--allow-empty", "-m", "unmerged work")
    feature = _git(upstream, "rev-parse", "HEAD")
    _git(upstream, "switch", "-q", "develop")
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(upstream), str(work))
    return work, develop, feature


def test_a_worktree_is_cut_from_the_named_base(tmp_path: Path) -> None:
    work, _, feature = _cloned(tmp_path)
    tree = tmp_path / "stacked"
    cut(work, tree, "feature/y", "feature/x")
    assert _git(tree, "rev-parse", "HEAD") == feature
    assert _git(tree, "rev-parse", "--abbrev-ref", "HEAD") == "feature/y"


def test_without_a_base_a_worktree_is_cut_from_develop(tmp_path: Path) -> None:
    work, develop, _ = _cloned(tmp_path)
    tree = tmp_path / "plain"
    cut(work, tree, "feature/y", None)
    assert _git(tree, "rev-parse", "HEAD") == develop


@pytest.mark.parametrize("base", ["main", "develop"])
def test_a_protected_base_is_refused(tmp_path: Path, base: str) -> None:
    work, _, _ = _cloned(tmp_path)
    tree = tmp_path / "refused"
    with pytest.raises(SystemExit) as refused:
        cut(work, tree, "feature/y", base)
    assert "only a feature branch on origin is a base" in str(refused.value), refused.value
    assert not tree.exists()


def test_a_base_that_is_not_on_origin_is_refused(tmp_path: Path) -> None:
    work, _, _ = _cloned(tmp_path)
    tree = tmp_path / "absent"
    with pytest.raises(SystemExit) as refused:
        cut(work, tree, "feature/y", "feature/missing")
    assert "does not exist on origin" in str(refused.value), refused.value
    assert not tree.exists()
