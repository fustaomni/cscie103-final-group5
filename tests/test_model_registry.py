# tests/test_model_registry.py
"""E.1: the baseline is registered under its name, the model and its version tagged BASELINE."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pytest
from pydantic import ValidationError

from prosumers_pipeline.baseline import NAME, TAG, register
from prosumers_pipeline.training import MAE, ReproducibilityRecord, log_run


@dataclass
class _Version:
    version: str


@dataclass
class _Registry:
    """A registry that records every call, standing in for mlflow.MlflowClient."""

    models: dict[str, dict[str, str]] = field(default_factory=dict)
    versions: list[tuple[str, str, str | None, dict[str, str]]] = field(default_factory=list)

    def create_registered_model(self, name: str, tags: dict[str, str] | None = None) -> object:
        self.models[name] = dict(tags or {})
        return name

    def create_model_version(
        self,
        name: str,
        source: str,
        run_id: str | None = None,
        tags: dict[str, str] | None = None,
    ) -> _Version:
        self.versions.append((name, source, run_id, dict(tags or {})))
        return _Version(str(len(self.versions)))


def test_the_baseline_is_registered_and_tagged() -> None:
    """The baseline is registered by name, and both the model and its version carry BASELINE."""
    registry = _Registry()
    version = register(registry, "runs:/abc/model", "abc")
    assert version == "1", version
    assert registry.models == {NAME: {TAG: "true"}}, registry.models
    assert registry.versions == [(NAME, "runs:/abc/model", "abc", {TAG: "true"})], registry


@dataclass
class _Tracker:
    """A tracker that records every call, standing in for mlflow.MlflowClient."""

    runs: set[str] = field(default_factory=set)
    tags: dict[str, str] = field(default_factory=dict)
    params: dict[str, str] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)

    def set_tag(self, run_id: str, key: str, value: str) -> object:
        self.runs.add(run_id)
        self.tags[key] = value
        return None

    def log_param(self, run_id: str, key: str, value: str) -> object:
        self.runs.add(run_id)
        self.params[key] = value
        return None

    def log_metric(self, run_id: str, key: str, value: float) -> object:
        self.runs.add(run_id)
        self.metrics[key] = value
        return None


RECORD = {
    "git_commit": "a" * 40,
    "feature_table_version": 7,
    "train_end": date(2023, 1, 31),
    "validation_end": date(2023, 3, 31),
    "test_end": date(2023, 5, 31),
    "parameters": {"max_depth": "6"},
    "packages": {"lightgbm": "4.6.0"},
}


def test_every_run_logs_its_reproducibility_record() -> None:
    """E.3: commit, feature-table version, split dates, packages, parameters and the test MAE."""
    tracker = _Tracker()
    log_run(tracker, "run-1", ReproducibilityRecord.model_validate(RECORD), 12.5)
    assert tracker.runs == {"run-1"}, tracker.runs
    assert tracker.tags == {
        "git_commit": "a" * 40,
        "feature_table_version": "7",
        "split.train_end": "2023-01-31",
        "split.validation_end": "2023-03-31",
        "split.test_end": "2023-05-31",
        "package.lightgbm": "4.6.0",
    }, tracker.tags
    assert tracker.params == {"max_depth": "6"}, tracker.params
    assert tracker.metrics == {MAE: 12.5}, tracker.metrics


def test_a_split_out_of_order_is_refused() -> None:
    """A test window that ends before validation does is refused at the boundary."""
    with pytest.raises(ValidationError):
        ReproducibilityRecord.model_validate(RECORD | {"test_end": date(2023, 2, 28)})
