# tests/test_worktree_refresh.py
"""A refreshed worktree's environment follows its lock, exactly as sync's does (D.103).

sync installs a changed uv.lock after pulling (D.38); refresh rebased onto a develop whose lock
had gained type stubs and left the old environment in place, so types failed on a file the branch
never touched. A finished refresh now calls the same follow_lock with the same before-commit; a
lock that changed but would not install fails the refresh rather than reporting success; and a
stopped merge never touches the environment, since its tree is mid-merge (D.298).

THE FIRST TESTS OF REFRESH. git, the status check, the fetch and follow_lock are all faked, so
nothing is merged and nothing installed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import env_sync
import machine_trust
import worktree
from env_sync import EnvironmentSync
from plan_models import ProjectPlan

BEFORE, AFTER, TARGET = "a" * 40, "b" * 40, "c" * 40
CHANGED = EnvironmentSync(lock_changed=True, installed=True, install_exit_code=0)
UNCHANGED = EnvironmentSync(lock_changed=False, installed=False, install_exit_code=None)
BROKEN = EnvironmentSync(lock_changed=True, installed=False, install_exit_code=1)


def _done(code: int, out: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, "")


def _setup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    merge: int,
    synced: EnvironmentSync,
    log: list[tuple[str, ...]] | None = None,
) -> list[tuple[Path, str]]:
    """Fake every boundary refresh crosses; return the follow_lock calls it makes."""
    calls: list[tuple[Path, str]] = []
    heads = iter([BEFORE, AFTER])

    def git_run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        if log is not None:
            log.append(args)
        if args == ("rev-parse", "HEAD"):
            return _done(0, next(heads))
        if args == ("rev-parse", "origin/develop"):
            return _done(0, TARGET)
        return _done(merge if args[0] == "merge" else 0)

    def follow(path: Path, before: str) -> EnvironmentSync:
        calls.append((path, before))
        return synced

    def clean(*_: object, **__: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 0, b"", b"")

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path)
    monkeypatch.setattr(worktree, "branch_steps", lambda branch, root: ("D.999",))
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    # THE STDLIB MODULE ITSELF: worktree only imports it, and imports are not re-exported.
    monkeypatch.setattr(subprocess, "run", clean)
    monkeypatch.setattr(env_sync, "follow_lock", follow)
    monkeypatch.setattr(machine_trust, "trust_merged", lambda path: ())
    return calls


def test_a_refresh_merges_without_committing_until_its_configs_are_trusted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D.451: the merge is held, its changed configs trusted, and only then committed."""
    log: list[tuple[str, ...]] = []
    _setup(monkeypatch, tmp_path, merge=0, synced=UNCHANGED, log=log)

    def trust_merged(path: Path) -> tuple[machine_trust.TrustDecision, ...]:
        log.append(("trust", str(path)))
        return ()

    monkeypatch.setattr(machine_trust, "trust_merged", trust_merged)
    assert worktree.cmd_refresh("probe") == 0
    steps = [entry for entry in log if entry[0] in {"merge", "trust", "commit"}]
    assert [entry[0] for entry in steps] == ["merge", "trust", "commit"], log
    assert "--no-commit" in steps[0], steps


def test_a_finished_refresh_follows_the_lock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _setup(monkeypatch, tmp_path, merge=0, synced=CHANGED)
    assert worktree.cmd_refresh("probe") == 0
    assert calls == [(tmp_path, BEFORE)], calls


def test_a_stopped_refresh_never_touches_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Mid-merge, the lock may hold conflict markers: nothing is installed from it."""
    calls = _setup(monkeypatch, tmp_path, merge=1, synced=CHANGED)
    with pytest.raises(SystemExit):
        worktree.cmd_refresh("probe")
    assert calls == [], calls


def test_a_lock_that_will_not_install_fails_the_refresh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Reporting success with an environment that no longer matches the lock is the defect."""
    _setup(monkeypatch, tmp_path, merge=0, synced=BROKEN)
    with pytest.raises(SystemExit) as stopped:
        worktree.cmd_refresh("probe")
    assert "uv sync --locked exited 1" in str(stopped.value.code), stopped.value.code


def test_an_unchanged_lock_leaves_the_refresh_succeeding(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _setup(monkeypatch, tmp_path, merge=0, synced=UNCHANGED)
    assert worktree.cmd_refresh("probe") == 0


def test_a_branch_plan_the_model_cannot_read_is_refused_as_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.483: a branch plan this checkout cannot read is refused as data, never a traceback."""
    _setup(monkeypatch, tmp_path, 0, UNCHANGED)

    def unreadable(branch: str, root: Path) -> tuple[str, ...]:
        ProjectPlan.model_validate({"contract": "project-plan/v2"})
        return ()

    monkeypatch.setattr(worktree, "branch_steps", unreadable)
    assert worktree.cmd_refresh("plan-v2") == 2
    assert '"code": "plan_unreadable"' in capsys.readouterr().out


def test_a_branch_no_step_names_is_refused_before_any_merge(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """D.373: with no plan step to name, the merge commit could only be held by commit-msg."""
    calls = _setup(monkeypatch, tmp_path, merge=0, synced=UNCHANGED)
    monkeypatch.setattr(worktree, "branch_steps", lambda branch, root: ())
    with pytest.raises(SystemExit, match="no plan step"):
        worktree.cmd_refresh("probe")
    assert calls == [], calls
