# tests/test_gate_deadlines.py
"""Every gate deadline covers twice the slowest runtime recorded for it (D.462)."""

from __future__ import annotations

from check_all import GATES
from gate_runtimes import Runtime, recorded, shortfalls, unknown

DEADLINES = {spec.name: spec.timeout_seconds for spec in GATES}


def test_every_deadline_covers_twice_its_slowest_recorded_runtime() -> None:
    runtimes = recorded()
    assert runtimes, "no runtime is recorded"
    short = shortfalls(DEADLINES, runtimes)
    assert short == (), short


def test_a_timed_out_runtime_counts_as_at_least_its_deadline() -> None:
    """A run killed at 300 seconds took at least 300, whatever its own clock read."""
    hung = Runtime(
        gate="lint", machine="fas-ondemand", seconds=10.0, timed_out=True, deadline=300.0, run="r"
    )
    assert shortfalls({"lint": 599.0}, (hung,)) == ("lint: 599s < 600s",)
    assert shortfalls({"lint": 600.0}, (hung,)) == ()


def test_a_runtime_naming_no_declared_gate_is_refused() -> None:
    stray = Runtime(gate="no such gate", machine="fas-ondemand", seconds=1.0, run="r")
    assert unknown(DEADLINES, (stray,)) == ("no such gate",)
    stale = unknown(DEADLINES, recorded())
    assert stale == (), stale
