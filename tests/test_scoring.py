# tests/test_scoring.py
"""E.6: the batch-scoring task writes one forecast per target hour from the Champion, once.

A rerun of a batch changes nothing; a later batch's forecast for an accepted key is logged to
ops_rejected_forecasts and never written; input that lacks a signature column is refused before
anything is written (ML-006, ML-007). The scoring constants are the ones both contracts declare.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import lakehouse
import pandas as pd
import pytest
from pyspark.sql import DataFrame, SparkSession

import forecast_acceptance
import scoring_binding
from nonvacuous import nonempty
from prosumers_pipeline.gold.tables import PREDICTIONS
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring.score import (
    GRAIN,
    LINEAGE,
    REJECTED_FORECASTS,
    Champion,
    SignatureError,
    forecasts,
    write_forecasts,
)

FEATURES = (
    "county INT, is_business BOOLEAN, product_type INT, is_consumption BOOLEAN, "
    "datetime TIMESTAMP_NTZ, x DOUBLE"
)
AT = datetime(2026, 12, 6, tzinfo=UTC)


@dataclass(frozen=True)
class _Doubling:
    """A model standing in for the Champion: each forecast is twice its input x."""

    def predict(self, frame: pd.DataFrame) -> list[float]:
        return [2.0 * value for value in frame["x"]]


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _features(spark: SparkSession) -> DataFrame:
    """Two target hours of one segment, each with its one input."""
    rows = [(0, False, 1, True, datetime(2023, 5, 31, hour), 1.0 + hour) for hour in range(2)]
    return spark.createDataFrame(rows, FEATURES)


def _held(spark: SparkSession, names: Names, table: str) -> list[tuple[object, ...]]:
    """Every row of the table, in a stable order."""
    return sorted(tuple(row) for row in spark.table(names.table(table)).collect())


def test_the_scoring_constants_are_the_ones_the_contracts_declare() -> None:
    """ML-006 and ML-007 name the grain, the lineage and the log scoring writes."""
    binding, acceptance = scoring_binding.observe(), forecast_acceptance.observe()
    assert tuple(binding.grain) == GRAIN, binding
    assert tuple(acceptance.key) == GRAIN, acceptance
    assert tuple(binding.lineage) == LINEAGE, binding
    assert binding.rejected_log == REJECTED_FORECASTS, binding
    assert acceptance.rejected_log == REJECTED_FORECASTS, acceptance
    assert (binding.write_mode, acceptance.matched_action) == ("MERGE", "none")
    assert acceptance.stamp == "accepted_at", acceptance


@pytest.mark.spark
def test_a_rerun_of_a_batch_changes_nothing_and_a_new_batch_is_logged_not_written(
    spark: SparkSession,
) -> None:
    """Batch b1 written twice is written once; batch b2 for the same keys is only logged."""
    first = Champion(model=_Doubling(), inputs=("x",), version="1", run_id="run-1")
    later = Champion(model=_Doubling(), inputs=("x",), version="2", run_id="run-2")
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        features = _features(spark)
        b1 = forecasts(features, first, batch_id="b1", origin_manifest_id="m1", accepted_at=AT)
        write_forecasts(spark, names, b1)
        written = list(nonempty(_held(spark, names, PREDICTIONS)))
        write_forecasts(spark, names, b1)
        assert _held(spark, names, PREDICTIONS) == written, written
        assert _held(spark, names, REJECTED_FORECASTS) == [], "a rerun logged a rejection"
        b2 = forecasts(features, later, batch_id="b2", origin_manifest_id="m2", accepted_at=AT)
        write_forecasts(spark, names, b2)
        write_forecasts(spark, names, b2)
        assert _held(spark, names, PREDICTIONS) == written, written
        logged = nonempty(spark.table(names.table(REJECTED_FORECASTS)).collect())
    assert len(written) == 2, written
    assert sorted(row["batch_id"] for row in logged) == ["b2", "b2"], logged
    assert sorted(row["forecast_kwh"] for row in logged) == [2.0, 4.0], logged


@pytest.mark.spark
def test_scoring_refuses_input_that_breaks_the_model_signature(spark: SparkSession) -> None:
    """Input without a signature column is refused, and predictions stays empty."""
    champion = Champion(model=_Doubling(), inputs=("x", "y"), version="1", run_id="run-1")
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        with pytest.raises(SignatureError, match="lacks y"):
            forecasts(
                _features(spark), champion, batch_id="b1", origin_manifest_id="m1", accepted_at=AT
            )
        assert spark.table(names.table(PREDICTIONS)).count() == 0
