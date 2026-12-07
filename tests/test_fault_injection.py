# tests/test_fault_injection.py
"""F.162: a failure injected at one declared write fails a run only before its first repair.

The points are read from contracts/retry-recovery.toml and held equal to the ones the wheel
carries, and each declared write is wired before and after it in the entry point that makes it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from prosumers_pipeline.runtime import (
    INJECTION_POINTS,
    NO_FAULT,
    WRITES,
    InjectedFailureError,
    checkpoint,
    settings,
)

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "contracts" / "retry-recovery.toml"
PACKAGE = ROOT / "src" / "prosumers_pipeline"
BASE = ["--catalog=cscie103_final_group5", "--schema=prosumers"]
WIRED = {
    "bronze": "bronze/job.py",
    "silver": "silver/job.py",
    "gold": "gold/job.py",
    "predictions": "scoring/job.py",
    "run_record": "bronze/manifest.py",
}


def test_the_named_stage_fails_only_before_any_repair() -> None:
    """The named point fails while repair_count is 0; no other point does, and a repair passes."""
    first = settings([*BASE, "--inject_failure=gold:after", "--repair_count=0"])
    with pytest.raises(InjectedFailureError, match="gold:after"):
        checkpoint(first, "gold", "after")
    checkpoint(first, "gold", "before")
    checkpoint(first, "silver", "after")
    repaired = settings([*BASE, "--inject_failure=gold:after", "--repair_count=1"])
    checkpoint(repaired, "gold", "after")


def test_no_stage_fails_when_nothing_is_injected() -> None:
    """Empty by default, and empty as the job passes it: every declared point passes."""
    for known in (
        settings([*BASE, "--repair_count=0"]),
        settings([*BASE, "--inject_failure=", "--repair_count=0"]),
    ):
        assert known.inject_failure == NO_FAULT, known
        for point in INJECTION_POINTS:
            write, _, moment = point.partition(":")
            checkpoint(known, write, moment)


def test_an_undeclared_stage_is_refused() -> None:
    """A point the contract does not declare, or an unresolved repair_count, refuses the task."""
    for given in (
        "--inject_failure=fact:after",
        "--inject_failure=gold",
        "--repair_count={{job.repair_count}}",
    ):
        with pytest.raises(SystemExit):
            settings([*BASE, given])
    with pytest.raises(ValueError, match="fact:after"):
        checkpoint(settings(BASE), "fact", "after")


def test_the_injection_points_are_the_contracts() -> None:
    """The wheel's points equal contracts/retry-recovery.toml's, write for write."""
    declared = tomllib.loads(CONTRACT.read_text(encoding="utf-8"))
    assert tuple(declared["writes"]) == WRITES, declared
    befores = {f"{write}:before" for write in declared["injected_before"]}
    afters = {f"{write}:after" for write in declared["injected_after"]}
    assert set(INJECTION_POINTS) == befores | afters, declared


def test_every_declared_write_is_wired_before_and_after() -> None:
    """Each declared write is guarded on both sides in the entry point that makes it."""
    assert set(WIRED) == set(WRITES), WIRED
    guarded = {
        f"{write}:{moment}"
        for write, module in WIRED.items()
        for moment in ("before", "after")
        if f'checkpoint(known, "{write}", "{moment}")' in (PACKAGE / module).read_text("utf-8")
    }
    assert guarded == set(INJECTION_POINTS), sorted(set(INJECTION_POINTS) - guarded)
