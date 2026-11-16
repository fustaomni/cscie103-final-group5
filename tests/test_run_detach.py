# tests/test_run_detach.py
"""A declared task runs in its own session, recorded, then read back to its exit (D.428)."""

from __future__ import annotations

import os
import signal
import sys
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

import run_detach
import run_watch
from run_detach import DetachedRun, launch, watch

DECLARED = frozenset({"probe"})
SUMMARY = '{"contract": "run-summary/v2", "exit_code": 3}'


def _sleeper(task: str, args: Sequence[str]) -> list[str]:
    return [sys.executable, "-c", "import time; time.sleep(30)"]


def _finisher(task: str, args: Sequence[str]) -> list[str]:
    script = f"import time; time.sleep(1); print({SUMMARY!r})"
    return [sys.executable, "-c", script]


def test_a_detached_run_survives_its_terminal_closing(tmp_path: Path) -> None:
    run = launch("probe", (), declared=DECLARED, runs=tmp_path, command=_sleeper)
    assert run.pid is not None, run
    try:
        assert os.getsid(run.pid) != os.getsid(0), "the run shares this terminal's session"
    finally:
        os.kill(run.pid, signal.SIGTERM)


def test_the_launch_is_recorded_with_its_task_pid_and_log(tmp_path: Path) -> None:
    run = launch("probe", ("--flag",), declared=DECLARED, runs=tmp_path, command=_sleeper)
    try:
        record = tmp_path / f"{run.id}.json"
        kept = DetachedRun.model_validate_json(record.read_text(encoding="utf-8"))
        assert (kept.task, kept.args, kept.pid) == ("probe", ("--flag",), run.pid), kept
        assert Path(kept.log).exists(), kept
    finally:
        if run.pid is not None:
            os.kill(run.pid, signal.SIGTERM)


def test_run_watch_reports_running_then_the_exit_code(tmp_path: Path) -> None:
    run = launch("probe", (), declared=DECLARED, runs=tmp_path, command=_finisher)
    assert watch(run.id, runs=tmp_path).running, "a run that has not finished reads as stopped"
    deadline = time.monotonic() + 20
    state = watch(run.id, runs=tmp_path)
    while state.running and time.monotonic() < deadline:
        time.sleep(0.2)
        state = watch(run.id, runs=tmp_path)
    assert (state.running, state.exit_code) == (False, 3), state


def test_an_undeclared_task_is_refused(tmp_path: Path) -> None:
    run = launch("unknown", (), declared=DECLARED, runs=tmp_path, command=_sleeper)
    assert (run.declared, run.pid) == (False, None), run
    assert not Path(run.log).exists(), run


def test_an_undeclared_task_is_refused_on_the_spine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_detach, "RUNS", tmp_path)
    assert run_detach.main(["no-such-task"]) != 0
    assert not list(tmp_path.glob("*.log"))


def test_an_unknown_run_is_refused_on_the_spine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_detach, "RUNS", tmp_path)
    assert run_watch.main(["no-such-run"]) != 0
