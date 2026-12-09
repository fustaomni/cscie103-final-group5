# tests/test_gate_lock.py
"""Heavy gates take one machine-wide lock, and waiting never spends a deadline (D.525).

Concurrent worktrees each ran check, and their test gates timed out against each other: every
run was slowed by the others, and each deadline counted the contention as its own runtime.
These proofs drive run_gate itself with real child processes.
"""

from __future__ import annotations

import fcntl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import check_all
from check_all import GateSpec, run_gate

MARK = "\n".join(
    (
        "import pathlib, sys, time",
        "start = time.time()",
        "time.sleep(0.5)",
        "pathlib.Path(sys.argv[1]).write_text(f'{start} {time.time()}')",
        "",
    )
)


def _heavy(name: str, *command: str, timeout: float = 30.0) -> GateSpec:
    return GateSpec(
        name=name,
        command=(sys.executable, *command),
        runs_in_hooks=False,
        timeout_seconds=timeout,
        heavy=True,
    )


def _span(mark: Path) -> tuple[float, float]:
    start, end = mark.read_text(encoding="utf-8").split()
    return float(start), float(end)


def test_two_checks_hold_the_heavy_gates_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.525: two heavy gates started at once never overlap; the second queues."""
    monkeypatch.setattr(check_all, "GATE_LOCK", tmp_path / "gates.lock")
    marks = (tmp_path / "first", tmp_path / "second")
    specs = [_heavy(mark.name, "-c", MARK, str(mark)) for mark in marks]
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = list(pool.map(run_gate, specs))
    assert [ran.state for ran in runs] == ["executed_passed", "executed_passed"], runs
    first, second = sorted(_span(mark) for mark in marks)
    assert first[1] <= second[0], (first, second)


def test_a_gate_waiting_for_the_lock_does_not_spend_its_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.525: a gate held off for two seconds still runs within its one-second deadline."""
    lock = tmp_path / "gates.lock"
    monkeypatch.setattr(check_all, "GATE_LOCK", lock)
    held = lock.open("a", encoding="utf-8")
    fcntl.flock(held, fcntl.LOCK_EX)
    releaser = threading.Timer(2.0, held.close)
    releaser.start()
    began = time.monotonic()
    waited = 0.0
    try:
        ran = run_gate(_heavy("test", "-c", "import time; time.sleep(0.2)", timeout=1.0))
        waited = time.monotonic() - began
    finally:
        releaser.join()
    assert waited >= 1.5, "the gate never waited for the held lock"
    assert ran.state == "executed_passed", ran
