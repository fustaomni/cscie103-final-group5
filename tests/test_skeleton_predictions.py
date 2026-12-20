# tests/test_skeleton_predictions.py
"""F.245: the skeleton record judges run 1's forecasts whether ML-007 accepted or rejected them.

Run 1 of the skeleton re-scored keys earlier prod runs had accepted, so ML-007 logged every
forecast it made to ops_rejected_forecasts and wrote none to predictions, and the Predictions
check failed (deploy.yml run 50351428664). These proofs run the declared MLflow and Predictions
checks on SQLite tables holding the columns the checks read, and read the contract that refuses
a predictions check blind to rejected forecasts.
"""

from __future__ import annotations

import sqlite3
from string import Template

import pytest
from pydantic import ValidationError

from evidence_compose import RecordQueries, load_queries, tables
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring.score import REJECTED_FORECASTS

CREATE = (
    "CREATE TABLE predictions (county, is_business, product_type, is_consumption, datetime,"
    " forecast_kwh, model_version, batch_id, run_id)",
    "CREATE TABLE rejected (county, is_business, product_type, is_consumption, datetime,"
    " forecast_kwh, model_version, batch_id, run_id)",
)
INSERT = {
    "predictions": "INSERT INTO predictions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
    "rejected": "INSERT INTO rejected VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
}
# Run 1 is batch '1'; '0' is an earlier prod run that accepted the key first. Version 7 is the
# only registered version of the baseline.
VALUES = {
    "run": "2",
    "first_run": "1",
    "model_versions": "'7'",
    "predictions": "predictions",
    "rejected": "rejected",
}
KEY = (1, 0, 3, 1, "2023-05-30 00:00:00")
Row = tuple[object, ...]


def _row(batch: str, *, version: str | None = "7", run: str | None = "mlflow-run") -> Row:
    return (*KEY, 0.5, version, batch, run)


def _check(component: str) -> str:
    record = next(one for one in load_queries().records if one.name == "skeleton-run")
    sql = next(check.sql for check in record.checks if check.component == component)
    return Template(sql).substitute(VALUES)


def _defects(component: str, predictions: list[Row], rejected: list[Row]) -> list[Row]:
    db = sqlite3.connect(":memory:")
    try:
        for statement in CREATE:
            db.execute(statement)
        db.executemany(INSERT["predictions"], predictions)
        db.executemany(INSERT["rejected"], rejected)
        return db.execute(_check(component)).fetchall()
    finally:
        db.close()


def test_tables_name_the_rejected_forecasts() -> None:
    """F.245: ${rejected} is the table score.py logs rejected forecasts to, never typed."""
    names = Names("c", "s")
    assert tables(names)["rejected"] == names.table(REJECTED_FORECASTS)


def test_run_1_whose_forecasts_were_all_rejected_passes() -> None:
    """F.245: run 1 scored keys an earlier run accepted, so it logged them as rejected."""
    accepted, rejected = [_row("0")], [_row("1")]
    assert _defects("Predictions", accepted, rejected) == []
    assert _defects("MLflow", accepted, rejected) == []


def test_run_1_whose_forecasts_were_accepted_passes() -> None:
    """F.245: the first scoring of a key is accepted under run 1's batch, as before."""
    assert _defects("Predictions", [_row("1")], []) == []
    assert _defects("MLflow", [_row("1")], []) == []


def test_a_rejected_key_no_run_accepted_is_a_defect() -> None:
    """F.245: a forecast is rejected only for a key already accepted with its lineage."""
    assert _defects("Predictions", [], [_row("1")]) == [("1",)]
    assert _defects("Predictions", [_row("0", run=None)], [_row("1")]) == [("1",)]


def test_run_1_with_no_forecast_at_all_is_a_defect() -> None:
    """F.245: run 1 scored nothing when neither table holds a forecast under its batch."""
    assert _defects("Predictions", [_row("0")], []) == [("no forecast for run 1",)]


def test_a_rejected_forecast_of_an_unregistered_version_fails_mlflow() -> None:
    """F.245: the MLflow check reads the version of every forecast run 1 made."""
    assert _defects("MLflow", [_row("0")], [_row("1", version="9")]) == [("9",)]


def test_a_rerun_predictions_check_reading_no_rejected_is_refused() -> None:
    """F.245: the contract refuses a predictions check that cannot see rejected forecasts."""
    check = {
        "component": "Predictions",
        "kind": "sql",
        "describe": "predictions of run 1",
        "sql": "SELECT 1 FROM ${predictions} WHERE batch_id = '${first_run}'",
    }
    record = {
        "name": "rerun",
        "roles": ["first", "second"],
        "unchanged": "Integration",
        "checks": [check],
    }
    with pytest.raises(ValidationError, match=r"reads no \$\{rejected\}"):
        RecordQueries.model_validate(record)
