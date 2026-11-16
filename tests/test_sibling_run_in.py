# tests/test_sibling_run_in.py
"""sibling:run-in runs a task in a declared sibling's named worktree, through its gateway (D.480).

A sibling's feature work lives in its worktrees, beside its clone as <clone>-<slug>, while
sibling:run reaches only the clone itself. The worktree is accepted only when its .git file names
the clone's own worktrees directory for that slug; the register and location are replaced here.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import sibling_checkout

ENVIRON = {"PATH": "/usr/bin"}


def _clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    clone = tmp_path / "recsys"
    clone.mkdir()
    monkeypatch.setattr(sibling_checkout, "declared", lambda: (SimpleNamespace(name="recsys"),))
    monkeypatch.setattr(sibling_checkout, "_siblings_parent", lambda: tmp_path)
    monkeypatch.setattr(sibling_checkout, "located", lambda sibling, parent: clone)
    return clone


def _worktree(clone: Path, slug: str, gitdir: Path) -> Path:
    worktree = clone.parent / f"{clone.name}-{slug}"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
    return worktree


def _subject() -> ModuleType:
    module = importlib.import_module("sibling_checkout")
    assert hasattr(module, "_run_in_main"), "sibling_checkout has no _run_in_main"
    return module


def test_a_task_runs_in_the_named_worktree_through_its_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.480: mise run run <task> runs in <clone>-<slug>, its arguments unchanged."""
    clone = _clone(tmp_path, monkeypatch)
    worktree = _worktree(clone, "ms2", clone / ".git" / "worktrees" / "recsys-ms2")
    calls: list[tuple[list[str], Path]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append((command, cwd))
        return 0

    args = ["recsys", "ms2", "plan:status", "--x"]
    assert _subject()._run_in_main(args, run=run, environ=ENVIRON) == 0
    assert calls == [(["mise", "run", "run", "plan:status", "--x"], worktree)]


def test_a_directory_not_that_clones_worktree_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.480: a directory whose .git names another repository's worktree runs nothing."""
    clone = _clone(tmp_path, monkeypatch)
    _worktree(clone, "ms2", tmp_path / "elsewhere" / ".git" / "worktrees" / "ms2")
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    args = ["recsys", "ms2", "plan:status"]
    assert _subject()._run_in_main(args, run=run, environ=ENVIRON) != 0
    assert calls == []


def test_a_malformed_slug_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D.480: a slug that is not lowercase kebab-case runs nothing, even over a real worktree."""
    _clone(tmp_path, monkeypatch)
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    clone = tmp_path / "recsys"
    _worktree(clone, "MS2", clone / ".git" / "worktrees" / "recsys-MS2")
    args = ["recsys", "MS2", "plan:status"]
    assert _subject()._run_in_main(args, run=run, environ=ENVIRON) != 0
    assert calls == []


def test_an_absent_worktree_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D.480: a well-formed slug with no worktree behind it runs nothing."""
    _clone(tmp_path, monkeypatch)
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    args = ["recsys", "ms2", "plan:status"]
    assert _subject()._run_in_main(args, run=run, environ=ENVIRON) != 0
    assert calls == []
