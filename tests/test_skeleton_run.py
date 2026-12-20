# tests/test_skeleton_run.py
"""The walking skeleton passes all nine acceptance checks in one bundle-deployed run (F.1).

The run's record is committed at evidence/skeleton-run.json, because Databricks removes a run after
60 days. A run counts only when Databricks reports it TERMINATED with result SUCCESS, it names the
commit it deployed, every component contracts/skeleton-acceptance.toml declares has one passing
outcome, every table it reports holds rows, and run 2 left business data unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from contract_base import Reading
from skeleton_gate import observe

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "evidence" / "skeleton-run.json"
SHA = re.compile(r"[0-9a-f]{40}")


class _State(Reading):
    life_cycle_state: str
    result_state: str


class _Outcome(Reading):
    component: str
    passed: bool
    evidence: str


class _Run(Reading):
    run_id: int
    commit: str
    state: _State
    checks: tuple[_Outcome, ...]
    table_counts: dict[str, int]
    second_run_unchanged: bool


def _problems(run: _Run, components: tuple[str, ...]) -> list[str]:
    """Everything that keeps this record from proving F.1, each named."""
    problems: list[str] = []
    if (run.state.life_cycle_state, run.state.result_state) != ("TERMINATED", "SUCCESS"):
        ended = f"{run.state.life_cycle_state}/{run.state.result_state}"
        problems.append(f"run {run.run_id} is {ended}")
    if not SHA.fullmatch(run.commit):
        problems.append(f"the deployed commit {run.commit!r} is not a full sha")
    recorded = sorted(outcome.component for outcome in run.checks)
    if recorded != sorted(components):
        problems.append(f"the checks recorded {recorded} are not the declared {sorted(components)}")
    problems += [f"{one.component} failed" for one in run.checks if not one.passed]
    problems += [f"{one.component} records no evidence" for one in run.checks if not one.evidence]
    if not run.table_counts:
        problems.append("the run reports no table")
    problems += [f"{name} holds no rows" for name, rows in run.table_counts.items() if rows <= 0]
    if not run.second_run_unchanged:
        problems.append("run 2 changed business data")
    return problems


def _good(components: tuple[str, ...]) -> _Run:
    return _Run(
        run_id=455644833,
        commit="a" * 40,
        state=_State(life_cycle_state="TERMINATED", result_state="SUCCESS"),
        checks=tuple(_Outcome(component=one, passed=True, evidence="seen") for one in components),
        table_counts={"bronze_train": 1},
        second_run_unchanged=True,
    )


def test_every_acceptance_check_passes_on_one_run() -> None:
    """F.1: the committed record of one bundle-deployed run passes every declared check."""
    components = observe(ROOT).components
    assert len(components) >= 9, components
    assert RECORD.is_file(), f"{RECORD.relative_to(ROOT)} records no run yet"
    run = _Run.model_validate_json(RECORD.read_text(encoding="utf-8"))
    assert _problems(run, components) == [], _problems(run, components)


@pytest.mark.parametrize(
    ("broken", "named"),
    [
        ({"state": _State(life_cycle_state="TERMINATED", result_state="FAILED")}, "FAILED"),
        ({"commit": "main"}, "not a full sha"),
        ({"second_run_unchanged": False}, "run 2 changed"),
        ({"table_counts": {"bronze_train": 0}}, "holds no rows"),
        ({"table_counts": {}}, "no table"),
    ],
)
def test_a_record_that_does_not_prove_the_run_is_refused(
    broken: dict[str, object], named: str
) -> None:
    """F.1: a failed run, an unpinned commit, empty tables or a changed run 2 never pass."""
    components = observe(ROOT).components
    run = _good(components).model_copy(update=broken)
    found = _problems(run, components)
    assert any(named in problem for problem in found), found


def test_a_record_missing_a_declared_check_is_refused() -> None:
    """F.1: every component the skeleton declares has an outcome; one missing is named."""
    components = observe(ROOT).components
    run = _good(components)
    dropped = run.model_copy(update={"checks": run.checks[1:]})
    found = _problems(dropped, components)
    assert any("not the declared" in problem for problem in found), found
