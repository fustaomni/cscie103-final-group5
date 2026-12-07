# src/prosumers_pipeline/gold/fact.py
"""Gold: fact_energy_hourly by a set-based MERGE, and the three dimensions (B.8).

The fact holds one silver train row per key, with the hour's electricity price and the day's
gas prices. The MERGE inserts a new key, updates a key whose row_hash (a hash of its
measures) or whose highest block changed, and deletes a key the run's silver no longer has.
An unchanged rerun therefore inserts 0, updates 0 and deletes 0.

The fact is not an aggregate: silver has one row per fact key, so SUM(target) adds exactly
one row. A SUM would hide a duplicate, so the MERGE first proves silver holds one row per key.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import Column as SparkColumn
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.bronze.manifest import read_pinned
from prosumers_pipeline.gold.tables import (
    DIM_COUNTY,
    DIM_DATE,
    DIM_PRODUCT_TYPE,
    FACT,
    PREDICTIONS,
)
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import BLOCK, ELECTRICITY_PRICES, GAS_PRICES, TRAIN

KEY = ("county", "is_business", "product_type", "is_consumption", "hour_local")
MEASURES = (
    "energy_kwh",
    "electricity_price_eur_mwh",
    "gas_price_low_eur_mwh",
    "gas_price_high_eur_mwh",
)
FACT_COLUMNS = (
    *KEY,
    "local_date",
    *MEASURES,
    "source_row_count",
    "max_data_block_id",
    "origin_manifest_id",
    "row_hash",
)
HARJU_NAME = "HARJUMAA"
# The contract type names of Kaggle's Dataset Description for the competition.
PRODUCT_TYPES = {0: "Combined", 1: "Fixed", 2: "General service", 3: "Spot"}


class DuplicateKeyError(Exception):
    """A table that must hold one row per key holds more."""


@dataclass(frozen=True)
class MergeCounts:
    """What one MERGE did, read from the table's own history."""

    inserted: int
    updated: int
    deleted: int

    @property
    def unchanged(self) -> bool:
        """True when the MERGE inserted, updated and deleted no row.

        Delta can still rewrite data files and commit a new table version on such a run.
        """
        return (self.inserted, self.updated, self.deleted) == (0, 0, 0)


def last_version(spark: SparkSession, table: str) -> int:
    """The number of the table's latest commit."""
    row = DeltaTable.forName(spark, table).history(1).select("version").first()
    return -1 if row is None else int(row["version"])


def merge_counts(spark: SparkSession, table: str, since: int) -> MergeCounts:
    """The rows inserted, updated and deleted by the MERGE committed after version since.

    The MERGE is found by its version, not by being the table's latest commit: a commit of
    another kind may follow it. Without one, nothing was written.
    """
    history = DeltaTable.forName(spark, table).history()
    merges = (
        history.filter((fn.col("version") > since) & (fn.col("operation") == "MERGE"))
        .orderBy("version")
        .select("operationMetrics")
        .collect()
    )
    if not merges:
        return MergeCounts(0, 0, 0)
    metrics: dict[str, str] = dict(merges[0]["operationMetrics"])
    return MergeCounts(
        int(metrics.get("numTargetRowsInserted", "0")),
        int(metrics.get("numTargetRowsUpdated", "0")),
        int(metrics.get("numTargetRowsDeleted", "0")),
    )


def row_hash(*measures: str) -> SparkColumn:
    """A hash of the measures. NULL is written out, so a NULL in one measure is a value."""
    parts = [fn.coalesce(fn.col(name).cast("string"), fn.lit("NULL")) for name in measures]
    return fn.xxhash64(fn.concat_ws("|", *parts))


def one_row_per_key(frame: DataFrame, key: tuple[str, ...], what: str) -> None:
    """Stop unless the frame holds one row per key."""
    doubled = frame.groupBy(*key).count().filter(fn.col("count") > 1).count()
    if doubled:
        raise DuplicateKeyError(f"{what} holds {doubled} keys more than once")


def fact_rows(
    spark: SparkSession,
    names: Names,
    manifest_id: str,
    versions: Mapping[str, int] | None = None,
) -> DataFrame:
    """The source rows for the fact MERGE, computed from silver.

    With a version map, the three silver tables are read at the versions given for them,
    which the gold_merge task takes from the manifest selected by the configured run_id in
    that namespace (INT-004). When passed None, they are read as they are now.

    The price is joined on hour_local and on nothing else (B4); the gas prices on the date.
    Both joins are LEFT: a train row with no price keeps its row, with the price NULL.
    """
    train = read_pinned(spark, names, TRAIN.silver, versions)
    one_row_per_key(train, TRAIN.key, TRAIN.silver)
    prices = read_pinned(spark, names, ELECTRICITY_PRICES.silver, versions).select(
        fn.col("hour_local").alias("price_hour"),
        fn.col("euros_per_mwh").alias("electricity_price_eur_mwh"),
    )
    one_row_per_key(prices, ("price_hour",), "the price side of the price join")
    gas = read_pinned(spark, names, GAS_PRICES.silver, versions).select(
        fn.col("forecast_date").alias("gas_date"),
        fn.col("lowest_price_per_mwh").alias("gas_price_low_eur_mwh"),
        fn.col("highest_price_per_mwh").alias("gas_price_high_eur_mwh"),
    )
    summed = train.groupBy(
        "county",
        (fn.col("is_business") == 1).alias("is_business"),
        "product_type",
        (fn.col("is_consumption") == 1).alias("is_consumption"),
        "hour_local",
    ).agg(
        fn.sum("target").alias("energy_kwh"),
        fn.count(fn.lit(1)).cast("int").alias("source_row_count"),
        fn.max(BLOCK).alias("max_data_block_id"),
    )
    joined = (
        summed.withColumn("local_date", fn.col("hour_local").cast("date"))
        .join(prices, fn.col("hour_local") == fn.col("price_hour"), "left")
        .join(gas, fn.col("local_date") == fn.col("gas_date"), "left")
    )
    return (
        joined.withColumn("origin_manifest_id", fn.lit(manifest_id))
        .withColumn("row_hash", row_hash(*MEASURES))
        .select(*FACT_COLUMNS)
    )


def merge_fact(
    spark: SparkSession,
    names: Names,
    manifest_id: str,
    versions: Mapping[str, int] | None = None,
) -> MergeCounts:
    """Bring the fact to what silver holds now, and report what the MERGE wrote.

    With a version map, silver is read at the versions given (fact_rows); when passed None,
    as it is now.

    A matched row is updated when its row_hash or its max_data_block_id differs. A higher
    block that leaves the measures unchanged therefore still moves the row's block, so
    max_data_block_id is the highest block among the silver rows summed into the row, as
    gold-shapes.toml defines it. A row whose measures and block are both unchanged is left
    as it is.
    """
    fact = names.table(FACT)
    before = last_version(spark, fact)
    changed = [name for name in FACT_COLUMNS if name not in KEY]
    (
        DeltaTable.forName(spark, fact)
        .alias("f")
        .merge(
            fact_rows(spark, names, manifest_id, versions).alias("s"),
            " AND ".join(f"f.{name} = s.{name}" for name in KEY),
        )
        .whenMatchedUpdate(
            condition=(
                "NOT (f.row_hash <=> s.row_hash) "
                "OR NOT (f.max_data_block_id <=> s.max_data_block_id)"
            ),
            set={name: f"s.{name}" for name in changed},
        )
        .whenNotMatchedInsert(values={name: f"s.{name}" for name in FACT_COLUMNS})
        .whenNotMatchedBySourceDelete()
        .execute()
    )
    return merge_counts(spark, fact, before)


def county_names(path: str) -> dict[int, str]:
    """The county names of county_id_to_name_map.json, by county ID."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    return {int(county): str(name) for county, name in document.items()}


def write_dimensions(spark: SparkSession, names: Names, counties: Mapping[int, str]) -> None:
    """Replace the three dimensions with INSERT OVERWRITE.

    is_harju is set on the county whose name in the map is HARJUMAA: the ID is read, not
    assumed (PDF p.12).
    """
    county_rows = [(county, name, name == HARJU_NAME) for county, name in sorted(counties.items())]
    spark.createDataFrame(
        county_rows, "county INT, county_name STRING, is_harju BOOLEAN"
    ).write.insertInto(names.table(DIM_COUNTY), overwrite=True)
    spark.createDataFrame(
        sorted(PRODUCT_TYPES.items()), "product_type INT, product_type_name STRING"
    ).write.insertInto(names.table(DIM_PRODUCT_TYPE), overwrite=True)
    write_dates(spark, names)


def write_dates(spark: SparkSession, names: Names, through: date | None = None) -> None:
    """Replace dim_date with every date the fact and the forecasts need.

    The first date is the earlier of the fact's first date and the first date a forecast is
    for. The last date is the latest of three: the day after the fact's last date, the last
    date a forecast in predictions is for, and through, the day the run forecasts, when the
    caller knows it. A forecast exists before its actual (PDF p.10), so the report needs the
    forecast's date here before the fact has it. Every date has 24 hourly slots (B3).
    """
    span = spark.table(names.table(FACT)).agg(
        fn.min("local_date").alias("first"), fn.date_add(fn.max("local_date"), 1).alias("last")
    )
    starts, ends = [fn.col("first")], [fn.col("last")]
    if spark.catalog.tableExists(names.table(PREDICTIONS)):
        forecast_date = fn.col("datetime").cast("date")
        span = span.crossJoin(
            spark.table(names.table(PREDICTIONS)).agg(
                fn.min(forecast_date).alias("first_forecast"),
                fn.max(forecast_date).alias("last_forecast"),
            )
        )
        starts.append(fn.col("first_forecast"))
        ends.append(fn.col("last_forecast"))
    if through is not None:
        ends.append(fn.lit(through))
    # least and greatest skip a NULL, so an empty fact or no forecast leaves the other side.
    first = fn.least(*starts) if len(starts) > 1 else starts[0]
    last = fn.greatest(*ends) if len(ends) > 1 else ends[0]
    dates = span.select(first.alias("first"), last.alias("last")).filter(
        fn.col("first").isNotNull() & fn.col("last").isNotNull()
    )
    days = dates.select(
        fn.explode(fn.sequence(fn.col("first"), fn.col("last"))).alias("local_date")
    )
    weekday = fn.weekday("local_date") + 1
    days.select(
        "local_date",
        fn.year("local_date").alias("year"),
        fn.month("local_date").alias("month"),
        weekday.alias("day_of_week"),
        (weekday >= 6).alias("is_weekend"),
        fn.lit(24).alias("hours_in_day"),
    ).write.insertInto(names.table(DIM_DATE), overwrite=True)
