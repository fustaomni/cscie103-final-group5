# src/prosumers_pipeline/scoring/score.py
"""E.6: the batch-scoring task's work, one forecast per target hour, written once.

The model is the registered Champion (ML-006), handed in with its signature's input names, its
version and its training run. Input that lacks a signature column is refused before anything is
written. Each forecast carries batch_id, model_version and run_id on the full grain and is
MERGEd insert-only into predictions, so a key already accepted is never overwritten (ML-007): a
later batch's forecast for it is logged to ops_rejected_forecasts instead, and rerunning a batch
changes nothing in either table.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import pandas as pd
from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.tables import PREDICTIONS, create_predictions
from prosumers_pipeline.runtime import Names

GRAIN = ("county", "is_business", "product_type", "is_consumption", "datetime")
LINEAGE = ("batch_id", "model_version", "run_id")
REJECTED_FORECASTS = "ops_rejected_forecasts"
_KEYS = (
    "county INT, is_business BOOLEAN, product_type INT, is_consumption BOOLEAN, "
    "datetime TIMESTAMP_NTZ, forecast_kwh DOUBLE, "
)
SCORED = _KEYS + (
    "model_version STRING, origin_manifest_id STRING, batch_id STRING, run_id STRING, "
    "accepted_at TIMESTAMP"
)
REJECTED = _KEYS + ("batch_id STRING, model_version STRING, run_id STRING, rejected_at TIMESTAMP")


class SignatureError(ValueError):
    """The scoring input lacks a column the model's signature or the grain requires."""


class Model(Protocol):
    """The part of a loaded MLflow pyfunc model that scoring uses."""

    def predict(self, frame: pd.DataFrame) -> Sequence[float]: ...


@dataclass(frozen=True)
class Champion:
    """The model the Champion alias names, with its signature's inputs, version and run."""

    model: Model
    inputs: tuple[str, ...]
    version: str
    run_id: str


def forecasts(
    features: DataFrame,
    champion: Champion,
    *,
    batch_id: str,
    origin_manifest_id: str,
    accepted_at: datetime,
) -> DataFrame:
    """One forecast per row of features, on the full grain, carrying the batch's lineage."""
    missing = [name for name in (*GRAIN, *champion.inputs) if name not in features.columns]
    if missing:
        raise SignatureError(f"the scoring input lacks {', '.join(missing)}")
    rows = features.select(*GRAIN, *champion.inputs).collect()
    inputs = [[row[name] for name in champion.inputs] for row in rows]
    frame = pd.DataFrame(inputs, columns=list(champion.inputs))
    predicted = [float(value) for value in champion.model.predict(frame)]
    if len(predicted) != len(rows):
        raise SignatureError(f"the model gave {len(predicted)} forecasts for {len(rows)} rows")
    lineage = (champion.version, origin_manifest_id, batch_id, champion.run_id, accepted_at)
    data = [
        (*(row[name] for name in GRAIN), value, *lineage)
        for row, value in zip(rows, predicted, strict=True)
    ]
    return features.sparkSession.createDataFrame(data, SCORED)


def create_rejected(spark: SparkSession, names: Names) -> None:
    """Create ops_rejected_forecasts when it is missing."""
    table = names.table(REJECTED_FORECASTS)
    spark.sql(f"CREATE TABLE IF NOT EXISTS {table} ({REJECTED}) USING DELTA")


def write_forecasts(spark: SparkSession, names: Names, scored: DataFrame) -> None:
    """Log a later batch's forecasts for accepted keys, then insert the rest, each once."""
    create_predictions(spark, names)
    create_rejected(spark, names)
    table = names.table(PREDICTIONS)
    held = spark.table(table).select(*GRAIN, fn.col("batch_id").alias("_accepted_batch"))
    later = scored.join(held, list(GRAIN)).where(fn.col("_accepted_batch") != fn.col("batch_id"))
    stamp = fn.col("accepted_at").alias("rejected_at")
    rejected = later.select(*GRAIN, "forecast_kwh", *LINEAGE, stamp)
    logged = " AND ".join(f"r.`{name}` = l.`{name}`" for name in (*GRAIN, "batch_id"))
    log = DeltaTable.forName(spark, names.table(REJECTED_FORECASTS)).alias("r")
    log.merge(rejected.alias("l"), logged).whenNotMatchedInsertAll().execute()
    accepted = " AND ".join(f"p.`{name}` = s.`{name}`" for name in GRAIN)
    target = DeltaTable.forName(spark, table).alias("p")
    target.merge(scored.alias("s"), accepted).whenNotMatchedInsertAll().execute()
