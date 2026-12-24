# tests/test_worktree_sweep.py
"""worktree:sweep removes finished worktrees in one recorded run, and keeps every other (F.224).

A worktree is removed only when it is clean, is not the main one, and GitHub reports a merged pull
request at its tip that develop holds. The inventory and the remover are injected, so no proof
touches git or GitHub; runs.worktree_sweep still judges every proposal, so a filter that let the
main, an unmerged or a dirty worktree through is refused rather than obeyed.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from worktree_sweep import ROOT, Worktree, main


def _one(slug: str, *, trunk: bool = False, clean: bool = True, merged: bool = True) -> Worktree:
    branch = "develop" if trunk else f"feature/{slug}"
    path = f"/code/{ROOT.name}" if trunk else f"/code/{ROOT.name}-{slug}"
    return Worktree(
        path=path, branch=branch, main=trunk, clean=clean, merged_pr=merged, contained=merged
    )


class _Remover:
    """Records each worktree it is asked to remove, and removes nothing."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, one: Worktree) -> int:
        self.calls.append(one.path)
        return 0


def _sweep(
    capsys: pytest.CaptureFixture[str], entries: Sequence[Worktree]
) -> tuple[int, _Remover, str]:
    remover = _Remover()
    code = main(["--yes"], observe=lambda: tuple(entries), remove=remover)
    out = capsys.readouterr().out
    assert out, f"worktree:sweep printed nothing and exited {code}"
    return code, remover, str(json.loads(out)["message"])


def test_a_merged_clean_worktree_is_removed(capsys: pytest.CaptureFixture[str]) -> None:
    done = _one("done")
    code, remover, message = _sweep(capsys, (done,))
    assert (code, remover.calls) == (0, [done.path]), message
    assert "removed" in message and done.path in message, message


def test_an_unmerged_worktree_is_kept_and_named(capsys: pytest.CaptureFixture[str]) -> None:
    active, done = _one("active", merged=False), _one("done")
    code, remover, message = _sweep(capsys, (active, done))
    assert (code, remover.calls) == (0, [done.path]), message
    assert f"{active.path} kept: no merged pull request" in message, message


def test_a_dirty_worktree_is_kept_and_named(capsys: pytest.CaptureFixture[str]) -> None:
    dirty = _one("dirty", clean=False)
    code, remover, message = _sweep(capsys, (dirty,))
    assert (code, remover.calls) == (0, []), message
    assert f"{dirty.path} kept: it holds uncommitted changes" in message, message


def test_the_main_worktree_is_never_swept(capsys: pytest.CaptureFixture[str]) -> None:
    trunk = _one("", trunk=True)
    code, remover, message = _sweep(capsys, (trunk,))
    assert (code, remover.calls) == (0, []), message
    assert f"{trunk.path} kept: the main worktree is never swept" in message, message
