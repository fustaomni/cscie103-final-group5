# src/prosumers_pipeline/scoring/job.py
"""The daily job's scoring task (A.14, E.6): the entry point the wheel's metadata names.

It loads the model the Champion alias names from the registry (ML-006), reads the features the
features task wrote (contracts/job-dag.toml: score reads features and writes predictions), and
writes one forecast per target hour through score.write_forecasts. The batch is the job run:
batch_id and origin_manifest_id are its run id, as the gold task's manifest id is.
F.295: it then runs the backtest contracts/backtest.toml declares (scoring/backtest.py), which
reads bronze as of each origin's cutoff block and labels its batches apart from the live one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from mlflow import MlflowClient
from mlflow.models import Model as MlflowModel
from mlflow.pyfunc import spark_udf
from pyspark.sql import Column, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.baseline import NAME
from prosumers_pipeline.promotion import CHAMPION
from prosumers_pipeline.runtime import Names, checkpoint, log, session, settings
from prosumers_pipeline.scoring.backtest import backtest
from prosumers_pipeline.scoring.features import FEATURES
from prosumers_pipeline.scoring.score import Champion, SignatureError, forecasts, write_forecasts


@dataclass(frozen=True)
class _Registered:
    """The registered model as a Spark UDF: one double per row, scored on the executors."""

    scorer: Callable[[Column], Column]

    def predict(self, inputs: Column) -> Column:
        return self.scorer(inputs)


def champion(spark: SparkSession, names: Names) -> Champion:
    """The model the Champion alias names, its signature's inputs, version and training run.

    F.214: the model is named by the run's catalog and schema, as Unity Catalog registers it.
    """
    full = names.model(NAME)
    uri = f"models:/{full}@{CHAMPION}"
    held = MlflowClient().get_model_version_by_alias(full, CHAMPION)
    signature = MlflowModel.load(uri).signature
    if signature is None:
        raise SignatureError(f"{full}@{CHAMPION} carries no input signature to score against")
    inputs = tuple(str(name) for name in signature.inputs.input_names())
    scorer: Callable[[Column], Column] = spark_udf(spark, uri, result_type="double")
    version, run_id = str(held.version), str(held.run_id)
    return Champion(model=_Registered(scorer), inputs=inputs, version=version, run_id=run_id)


def main() -> None:
    """Run the scoring layer of the daily job."""
    spark, known = session(), settings()
    chosen = champion(spark, known.names)
    batch = fn.col("batch_id") == known.run_id
    features = spark.table(known.names.table(FEATURES)).where(batch)
    scored = forecasts(
        features,
        chosen,
        batch_id=known.run_id,
        origin_manifest_id=known.run_id,
        accepted_at=datetime.now(UTC),
    )
    checkpoint(known, "predictions", "before")
    write_forecasts(spark, known.names, scored)
    checkpoint(known, "predictions", "after")
    log(f"predictions: batch {known.run_id} scored by {NAME} version {chosen.version}")
    origins = backtest(spark, known.names, chosen, MlflowClient(), datetime.now(UTC))
    log(f"predictions: backtest wrote {len(origins)} origin(s) {origins} by {NAME}")
