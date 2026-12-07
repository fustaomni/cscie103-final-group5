# src/prosumers_pipeline/scoring/features.py
"""The daily DAG's features stage (F.2, F.156): the entry point the wheel's metadata names.

It writes the batch's rows into the features table the score task reads (contracts/job-dag.toml):
one per target hour, every feature contracts/model.toml declares, read as of the forecast's cutoff
block and written once per batch, keyed by the job run (contracts/as-of-features.toml).
"""

from __future__ import annotations

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession

from prosumers_pipeline.features.assemble import assemble, forecast_block
from prosumers_pipeline.runtime import Names, log, session, settings
from prosumers_pipeline.scoring.score import GRAIN

# The table the features task writes and the score task reads (contracts/job-dag.toml).
FEATURES = "features"


# The features table as contracts/schemas/predictions.toml agrees it: written once per batch.
FEATURES_DDL = (
    "county INT NOT NULL, is_business BOOLEAN NOT NULL, product_type INT NOT NULL, "
    "is_consumption BOOLEAN NOT NULL, datetime TIMESTAMP_NTZ NOT NULL, batch_id STRING NOT NULL, "
    "data_block_id INT NOT NULL, target_lag_2d DOUBLE, target_lag_7d DOUBLE, "
    "installed_capacity DOUBLE, euros_per_mwh DOUBLE, lowest_price_per_mwh DOUBLE, "
    "forecast_temperature DOUBLE, hour_of_day INT NOT NULL"
)


def create_features(spark: SparkSession, names: Names) -> None:
    """Create the features table when it is missing."""
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table(FEATURES)} ({FEATURES_DDL}) USING DELTA")


def write_features(spark: SparkSession, names: Names, rows: DataFrame) -> None:
    """Insert the batch's rows once: a rerun of a batch inserts nothing."""
    create_features(spark, names)
    on = " AND ".join(f"t.`{key}` = s.`{key}`" for key in (*GRAIN, "batch_id"))
    target = DeltaTable.forName(spark, names.table(FEATURES)).alias("t")
    target.merge(rows.alias("s"), on).whenNotMatchedInsertAll().execute()


def main() -> None:
    """Run the features stage of the daily job: the job run is the batch."""
    spark, known = session(), settings()
    cutoff = forecast_block(spark, known.names)
    rows = assemble(spark, known.names, cutoff=cutoff, batch_id=known.run_id)
    write_features(spark, known.names, rows)
    log(f"features: batch {known.run_id} at block {cutoff}")
