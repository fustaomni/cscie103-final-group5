# tests/test_model_task.py
"""F.215: the daily job's model task holds a champion before score runs.

Prod's score task found no registered model because no task registered one. The model task keeps
a champion already held, fills an absent one with the seasonal-naive baseline contracts/model.toml
names, and raises any other registry error rather than reading it as absence. F.296: a held
champion whose run holds no logged record, as prod's first baseline holds none, is published again.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from mlflow.exceptions import MlflowException

from prosumers_pipeline.scoring.backtest import TEST_END, VALIDATION_END
from prosumers_pipeline.scoring.model import (
    INPUT,
    LOGGED_TAGS,
    SIGNATURE,
    SeasonalNaive,
    ensure_champion,
)
from prosumers_pipeline.training import MAE

ROOT = Path(__file__).resolve().parent.parent
FULL = "c.s.prosumers_baseline"


# The record log_run writes on a run, and none: prod's first champion run 637cf87b holds none.
LOGGED = {tag: "logged" for tag in LOGGED_TAGS}


@dataclass(frozen=True)
class _Version:
    """A held version as the registry answers: Unity Catalog names its run, never its tags."""

    run_id: str | None


@dataclass(frozen=True)
class _Data:
    tags: dict[str, str]
    metrics: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class _Logged:
    data: _Data


class _Registry:
    """A registry recording every change, standing in for mlflow.MlflowClient."""

    def __init__(
        self, answer: Exception | None, tags: dict[str, str] = LOGGED, run_id: str | None = "r"
    ) -> None:
        self.answer = answer
        self.changes: list[tuple[str, ...]] = []
        self.tags, self.run_id = tags, run_id

    def get_model_version_by_alias(self, name: str, alias: str) -> object:
        if self.answer is not None:
            raise self.answer
        return _Version(self.run_id)

    def get_run(self, run_id: str) -> _Logged:
        return _Logged(_Data(self.tags, {MAE: 1.0} if self.tags else {}))

    def set_registered_model_tag(self, name: str, key: str, value: str) -> object:
        self.changes.append(("model tag", name, key, value))
        return None

    def set_model_version_tag(self, name: str, version: str, key: str, value: str) -> object:
        self.changes.append(("version tag", name, version, key, value))
        return None

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object:
        self.changes.append(("alias", name, alias, version))
        return None


def _answer(code: str) -> MlflowException:
    """A registry error carrying code, as the registry's REST answer sets it."""
    error = MlflowException(code.lower())
    error.error_code = code
    return error


def _published(calls: list[str]) -> str:
    calls.append("published")
    return "1"


def test_an_absent_champion_is_filled_by_the_baseline() -> None:
    """No champion: the baseline is published, tagged BASELINE and made champion as version 1."""
    registry = _Registry(_answer("RESOURCE_DOES_NOT_EXIST"))
    calls: list[str] = []
    version = ensure_champion(registry, FULL, lambda: _published(calls))
    assert (version, calls) == ("1", ["published"]), (version, calls)
    assert registry.changes == [
        ("model tag", FULL, "BASELINE", "true"),
        ("version tag", FULL, "1", "BASELINE", "true"),
        ("alias", FULL, "champion", "1"),
    ], registry.changes


def test_a_held_champion_is_kept() -> None:
    """A champion already held is never replaced: nothing is published and nothing changes."""
    registry = _Registry(None)
    calls: list[str] = []
    assert ensure_champion(registry, FULL, lambda: _published(calls)) is None
    assert (calls, registry.changes) == ([], []), (calls, registry.changes)


def test_an_unlogged_champion_is_published_again() -> None:
    """F.296: a held champion whose run holds no split is published again and made champion."""
    registry = _Registry(None, tags={})
    calls: list[str] = []
    version = ensure_champion(registry, FULL, lambda: _published(calls))
    assert (version, calls) == ("1", ["published"]), (version, calls)
    assert registry.changes[-1] == ("alias", FULL, "champion", "1"), registry.changes


def test_a_champion_without_a_run_is_published_again() -> None:
    """F.296: a held version naming no run holds no record either, so it is published again."""
    registry = _Registry(None, run_id=None)
    calls: list[str] = []
    assert ensure_champion(registry, FULL, lambda: _published(calls)) == "1"
    assert calls == ["published"], calls


def test_a_registered_run_holds_the_backtest_window() -> None:
    """F.296: no version registers unless its run holds both split tags the backtest reads."""
    assert {VALIDATION_END, TEST_END} <= set(LOGGED_TAGS), LOGGED_TAGS


def test_another_registry_error_is_raised() -> None:
    """Only an absent alias reads as absence; any other error stops the task."""
    registry = _Registry(_answer("INTERNAL_ERROR"))
    calls: list[str] = []
    with pytest.raises(MlflowException):
        ensure_champion(registry, FULL, lambda: _published(calls))
    assert (calls, registry.changes) == ([], []), (calls, registry.changes)


def test_the_baseline_forecasts_the_latest_eligible_day() -> None:
    """The baseline's one input is the latest-eligible-day lag model.toml declares, as is."""
    model = tomllib.loads((ROOT / "contracts" / "model.toml").read_text(encoding="utf-8"))
    assert model["baseline"] == "SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY", model["baseline"]
    assert INPUT in {one["name"] for one in model["features"]}, model["features"]
    assert INPUT == "target_lag_2d", INPUT
    assert SIGNATURE.inputs.input_names() == [INPUT], SIGNATURE
    assert SeasonalNaive().predict(None, {INPUT: [1.5, 2.0]}) == [1.5, 2.0]
