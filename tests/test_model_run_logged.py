# tests/test_model_run_logged.py
"""E.35: the model task knows the commit its bundle was deployed from.

The job declares git_commit once, defaulting to ${bundle.git.commit}, which the CLI reads from git
and never takes from config. Job parameters reach every keyword-configured wheel task, and
settings() keeps it, so the run the model task logs can name the code that trained it.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from prosumers_pipeline.runtime import settings
from prosumers_pipeline.scoring.model import (
    BASELINE,
    BASELINE_MAE,
    LOGGED_TAGS,
    TEST_WEEKS,
    VALIDATION_WEEKS,
    UnloggedRunError,
    log_measured,
    register_logged,
)
from prosumers_pipeline.training import MAE, ReproducibilityRecord

ROOT = Path(__file__).resolve().parents[1]
SHA = "0123456789abcdef0123456789abcdef01234567"
BASE = ["--catalog", "c", "--schema", "s"]


def test_the_deploy_commit_reaches_the_task_as_a_setting() -> None:
    assert settings([*BASE, f"--git_commit={SHA}"]).git_commit == SHA


def test_a_task_run_by_hand_carries_no_commit() -> None:
    assert settings(BASE).git_commit == ""


def test_the_job_passes_the_commit_the_bundle_was_deployed_from() -> None:
    job = (ROOT / "resources" / "daily_job.yml").read_text(encoding="utf-8")
    assert "        - name: git_commit\n          default: ${bundle.git.commit}\n" in job


BASE_RECORD = ReproducibilityRecord(
    git_commit=SHA,
    feature_table_version=3,
    train_end=date(2024, 1, 1),
    validation_end=date(2024, 2, 1),
    test_end=date(2024, 4, 1),
    parameters={"baseline": BASELINE},
    packages={"mlflow": "3"},
)


class _Tracker:
    """Records every call the model task makes through the tracker."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, object]] = []

    def set_tag(self, run_id: str, key: str, value: str) -> object:
        self.calls.append(("tag", run_id, key, value))
        return None

    def log_param(self, run_id: str, key: str, value: str) -> object:
        self.calls.append(("param", run_id, key, value))
        return None

    def log_metric(self, run_id: str, key: str, value: float) -> object:
        self.calls.append(("metric", run_id, key, value))
        return None


@dataclass(frozen=True)
class _Data:
    tags: dict[str, str]
    metrics: dict[str, float]


@dataclass(frozen=True)
class _Logged:
    data: _Data


class _Reader:
    def __init__(self, data: _Data) -> None:
        self._data = data

    def get_run(self, run_id: str) -> _Logged:
        return _Logged(self._data)


def test_the_model_task_logs_its_metrics_params_and_tags() -> None:
    tracker = _Tracker()
    log_measured(tracker, "run", BASE_RECORD, 12.5)
    assert ("tag", "run", "git_commit", SHA) in tracker.calls
    assert ("tag", "run", "feature_table_version", "3") in tracker.calls
    assert ("metric", "run", MAE, 12.5) in tracker.calls
    assert ("metric", "run", BASELINE_MAE, 12.5) in tracker.calls
    assert any(kind == "param" and key == "baseline" for kind, _, key, _ in tracker.calls)


def test_a_version_registered_without_its_logged_run_is_refused() -> None:
    registered: list[str] = []

    def register() -> str:
        registered.append("1")
        return "1"

    with pytest.raises(UnloggedRunError):
        register_logged(_Reader(_Data({}, {})), "run", register)
    assert registered == []
    held = _Data({tag: "x" for tag in LOGGED_TAGS}, {MAE: 1.0})
    assert register_logged(_Reader(held), "run", register) == "1"


def test_the_split_the_task_measures_is_the_one_the_model_contract_declares() -> None:
    model = tomllib.loads((ROOT / "contracts" / "model.toml").read_text(encoding="utf-8"))
    declared = (model["test_weeks"], model["validation_weeks"], model["baseline"])
    assert declared == (TEST_WEEKS, VALIDATION_WEEKS, BASELINE)
