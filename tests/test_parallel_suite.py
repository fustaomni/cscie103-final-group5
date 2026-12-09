# tests/test_parallel_suite.py
"""The test gates run across worker processes with work stealing, never on one (D.520)."""

from __future__ import annotations

from check_all import GATES, GateSpec

PARALLEL = ("-n", "auto", "--dist", "worksteal")


def _pytest_gates() -> tuple[GateSpec, ...]:
    return tuple(spec for spec in GATES if "pytest" in spec.command)


def _runs_across_workers(spec: GateSpec) -> bool:
    words = spec.command
    return any(words[at : at + len(PARALLEL)] == PARALLEL for at in range(len(words)))


def test_the_test_gates_run_across_workers() -> None:
    """Every test gate spreads its suite across workers, each stealing work as it frees.

    The project adds test (spark) (F.138) to the template's two; it is held to the same rule.
    """
    names = {spec.name for spec in _pytest_gates() if _runs_across_workers(spec)}
    assert names == {"test", "test (integration)", "test (spark)"}, names


def test_no_gate_runs_the_suite_on_one_worker() -> None:
    """Every gate that runs pytest declares its workers; none is left on one core."""
    gates = _pytest_gates()
    assert gates, "no gate runs pytest"
    single = [spec.name for spec in gates if not _runs_across_workers(spec)]
    assert single == [], single
