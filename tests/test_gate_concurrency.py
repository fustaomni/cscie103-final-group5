# tests/test_gate_concurrency.py
"""The gate's wall time is cut at its source (D.362).

Gates declared concurrent run beside one sequential lane; every gate still runs to completion
and every result is reported, in declared order. Concurrency is proved by a rendezvous, never
by timing: two gates each wait for the other, so a runner that ran them one after another would
leave the first waiting until its deadline. Each concurrent gate gets its own temporary root,
because concurrent pytest processes must not share one.
"""

from __future__ import annotations

import sys
from pathlib import Path

RENDEZVOUS = """
import os, pathlib, sys, time
here, other, seen = (pathlib.Path(arg) for arg in sys.argv[1:4])
here.touch()
seen.write_text(os.environ.get("PYTEST_DEBUG_TEMPROOT", ""), encoding="utf-8")
deadline = time.monotonic() + 20
while not other.exists():
    if time.monotonic() > deadline:
        sys.exit(1)
    time.sleep(0.05)
"""


def test_concurrent_gates_run_beside_the_sequential_lane(tmp_path: Path) -> None:
    """D.362: two concurrent gates meet; a sequential runner would leave one waiting."""
    from check_all import GateSpec, run_gates

    a, b = tmp_path / "a", tmp_path / "b"
    seen_a, seen_b = tmp_path / "seen-a", tmp_path / "seen-b"

    def meeting(name: str, here: Path, other: Path, seen: Path) -> GateSpec:
        return GateSpec(
            name=name,
            command=(sys.executable, "-c", RENDEZVOUS, str(here), str(other), str(seen)),
            runs_in_hooks=True,
            timeout_seconds=30.0,
            concurrent=True,
        )

    lane = GateSpec(
        name="lane",
        command=(sys.executable, "-c", "pass"),
        runs_in_hooks=True,
        timeout_seconds=30.0,
    )
    specs = (meeting("first", a, b, seen_a), lane, meeting("second", b, a, seen_b))

    runs = run_gates(specs, workers=3)

    assert [ran.name for ran in runs] == ["first", "lane", "second"]
    assert [ran.state for ran in runs] == ["executed_passed"] * 3, runs
    roots = (seen_a.read_text(encoding="utf-8"), seen_b.read_text(encoding="utf-8"))
    assert all(roots), roots
    assert roots[0] != roots[1], roots


def test_each_gate_reports_its_own_duration() -> None:
    """D.362: a gate's line names its time, so the slowest gate is visible without a report."""
    from check_all import GateRun, gate_line

    ran = GateRun(name="lint", state="executed_passed", duration_seconds=12.345, output="")
    line = gate_line(ran)
    assert line.startswith("PASS  lint"), line
    assert "12.3s" in line, line


def test_an_unwritable_report_is_refused_before_any_gate_runs(tmp_path: Path) -> None:
    """D.362: a report that cannot be written is refused first, never after every gate ran."""
    from check_all import GateSpec, run_check

    blocker = tmp_path / "a-file"
    blocker.write_text("", encoding="utf-8")
    marker = tmp_path / "gate-ran"
    gate = GateSpec(
        name="marker",
        command=(sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"),
        runs_in_hooks=True,
        timeout_seconds=30.0,
    )

    code = run_check(["check_all.py", "--report", str(blocker / "report.json")], (gate,))

    assert code != 0
    assert not marker.exists()
