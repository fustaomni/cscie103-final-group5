# tests/test_expected_coverage_wiring.py
"""The frozen profile is built by the silver task and follows the temporal split (F.210).

Prod run 958819045199152 failed in dispositions on TABLE_OR_VIEW_NOT_FOUND for
ops_expected_coverage: build_profile was proven (B.109) but no task of the daily job called it.
"""

from __future__ import annotations

import tomllib
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from prosumers_pipeline.quality import coverage
from prosumers_pipeline.silver import job as silver_job

ROOT = Path(__file__).resolve().parent.parent


class _Names:
    def table(self, name: str) -> str:
        return name


class _Counted:
    def count(self) -> int:
        return 0


class _Spark:
    def table(self, name: str) -> _Counted:
        return _Counted()


def test_the_training_end_follows_the_temporal_split() -> None:
    """F.210: the profile's training period ends where ML-003's validation begins."""
    split = (ROOT / "contracts" / "temporal-split.toml").read_text(encoding="utf-8")
    declared = tomllib.loads(split)
    held = (coverage.VALIDATION_WEEKS, coverage.TEST_WEEKS)
    assert held == (declared["validation_weeks"], declared["test_weeks"]), held
    assert coverage.training_end(date(2023, 5, 31)) == date(2023, 3, 8)


def test_the_silver_task_builds_the_frozen_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.210: ingest_silver builds the profile, so the task that reads it finds it."""
    names = _Names()
    built: list[object] = []

    def build(spark: object, given: object) -> int:
        built.append(given)
        return 0

    def settled() -> SimpleNamespace:
        return SimpleNamespace(names=names, checkpoints="checkpoints")

    def ignored(*args: object, **kwargs: object) -> None:
        return None

    monkeypatch.setattr(silver_job, "session", _Spark)
    monkeypatch.setattr(silver_job, "settings", settled)
    monkeypatch.setattr(silver_job, "run_silver_stream", ignored)
    monkeypatch.setattr(silver_job, "checkpoint", ignored)
    monkeypatch.setattr(silver_job, "log", ignored)
    monkeypatch.setattr(silver_job, "build_once", build)
    silver_job.main()
    assert built == [names], built
