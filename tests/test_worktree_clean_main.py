# tests/test_worktree_clean_main.py
"""F.286: worktree:clean names the main checkout as main, from any worktree of the repository.

The main checkout has no slug, so a stray untracked file there had no recorded way out, and
source:restore refuses an untracked path by design. git rev-parse --git-common-dir names the
repository's shared .git, whose parent is the main checkout, from the main checkout itself or
from any linked worktree.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from worktree_clean import MAIN, main, resolved

QUIET = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false")
AUTHOR = ("-c", "user.name=n", "-c", "user.email=n")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(("git", *QUIET, *args), cwd=cwd, check=True, capture_output=True)


def _repository(tmp_path: Path) -> tuple[Path, Path]:
    """A main checkout holding one commit, and a linked worktree beside it."""
    primary = tmp_path / "primary"
    primary.mkdir()
    _git(primary, "init", "--quiet")
    _git(primary, *AUTHOR, "commit", "--quiet", "--allow-empty", "-m", "init")
    linked = tmp_path / "linked"
    _git(primary, "worktree", "add", "--quiet", "-b", "lane", str(linked))
    return primary.resolve(), linked.resolve()


def test_main_resolves_to_the_main_checkout(tmp_path: Path) -> None:
    """F.286: from the main checkout or a linked worktree, main is the main checkout."""
    primary, linked = _repository(tmp_path)
    assert resolved(MAIN, linked).resolve() == primary
    assert resolved(MAIN, primary).resolve() == primary


def test_an_untracked_file_in_the_main_checkout_is_removed_with_yes(tmp_path: Path) -> None:
    """F.286: only the named untracked file in the main checkout goes; its neighbour stays."""
    primary, linked = _repository(tmp_path)
    stray = primary / "stray.json"
    stray.write_text("{}", encoding="utf-8")
    kept = primary / "kept.json"
    kept.write_text("{}", encoding="utf-8")
    code = main([MAIN, "--yes", "stray.json"], locate=lambda slug: resolved(slug, linked))
    assert code == 0
    assert not stray.exists()
    assert kept.exists()
