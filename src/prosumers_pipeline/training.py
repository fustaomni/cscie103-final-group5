# src/prosumers_pipeline/training.py
"""E.3: a trained model's run logs its test MAE and the record that reproduces it.

log_run() tags the run with its git commit, its feature-table version, its split dates and the
version of every package it trained with, logs each parameter, and logs the test MAE. It is
handed the part of mlflow.MlflowClient it uses, as baseline.register() is.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAE = "test_mae"


class ReproducibilityRecord(BaseModel):
    """What a run needs to be reproduced: code, data, split, parameters and packages."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    git_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    feature_table_version: int = Field(ge=0)
    train_end: date
    validation_end: date
    test_end: date
    parameters: dict[str, str]
    packages: dict[str, str] = Field(min_length=1)

    @model_validator(mode="after")
    def _split_in_order(self) -> Self:
        if not self.train_end < self.validation_end < self.test_end:
            raise ValueError("the split runs train, then validation, then test")
        return self


class Tracker(Protocol):
    """The part of mlflow.MlflowClient a training run logs through."""

    def set_tag(self, run_id: str, key: str, value: str) -> object: ...

    def log_param(self, run_id: str, key: str, value: str) -> object: ...

    def log_metric(self, run_id: str, key: str, value: float) -> object: ...


def log_run(tracker: Tracker, run_id: str, record: ReproducibilityRecord, test_mae: float) -> None:
    """Log the run's reproducibility record as tags and parameters, and its test MAE."""
    tracker.set_tag(run_id, "git_commit", record.git_commit)
    tracker.set_tag(run_id, "feature_table_version", str(record.feature_table_version))
    splits = (
        ("train_end", record.train_end),
        ("validation_end", record.validation_end),
        ("test_end", record.test_end),
    )
    for name, day in splits:
        tracker.set_tag(run_id, f"split.{name}", day.isoformat())
    for package, version in sorted(record.packages.items()):
        tracker.set_tag(run_id, f"package.{package}", version)
    for key, value in sorted(record.parameters.items()):
        tracker.log_param(run_id, key, value)
    tracker.log_metric(run_id, MAE, test_mae)
