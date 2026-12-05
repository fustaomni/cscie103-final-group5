# src/prosumers_pipeline/features/as_of.py
"""Basic features as known at a forecast's cutoff block, read from append-only bronze (E.2).

contracts/as-of-features.toml: a feature is rebuilt from bronze, never from latest-wins silver.
Per source only rows whose data_block_id is at or before the cutoff are eligible, and the winner
per business key is the highest eligible block. Two rows of one key in that block that disagree
on the source's compared values are refused, so the winner is never an arbitrary pick.

The typed columns come from the same Source declarations silver casts with, so a feature and
its silver column cannot be read two different ways. This module writes no table.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as fn

from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import (
    BLOCK,
    CLIENT,
    CORRUPT,
    ELECTRICITY_PRICES,
    FORECAST_WEATHER,
    GAS_PRICES,
    TRAIN,
    Source,
)

VALUE = "value"
_NEWEST = "_newest_block"
_VERSIONS = "_versions"


class AsOfConflictError(ValueError):
    """Two rows of one key, in the newest eligible block, disagree on the compared values."""


@dataclass(frozen=True)
class Feature:
    """One feature read from a source: the column it takes, and how far its hour is shifted."""

    source: Source
    column: str
    shift_hours: int = 0


# The six features of contracts/model.toml that a source carries. A lag is the target of an
# earlier hour, moved forward to the hour it is a feature of.
SOURCED: dict[str, Feature] = {
    "target_lag_2d": Feature(TRAIN, "target", 48),
    "target_lag_7d": Feature(TRAIN, "target", 168),
    "installed_capacity": Feature(CLIENT, "installed_capacity"),
    "euros_per_mwh": Feature(ELECTRICITY_PRICES, "euros_per_mwh"),
    "lowest_price_per_mwh": Feature(GAS_PRICES, "lowest_price_per_mwh"),
    "forecast_temperature": Feature(FORECAST_WEATHER, "temperature"),
}

# The calendar feature is computed from the hour itself, so no block can make it late.
CALENDAR: dict[str, str] = {"hour_of_day": "hour(hour_local)"}


def as_of(spark: SparkSession, table: str, source: Source, cutoff: int) -> DataFrame:
    """The source's typed rows as known at the cutoff block: one per key, from its newest block."""
    raw = fn.struct(*(fn.col(f"`{name}`") for name in source.header)).alias("raw")
    typed = (
        spark.table(table)
        .where(fn.col(f"`{CORRUPT}`").isNull())
        .select(raw)
        .select(*(fn.expr(column.expr).alias(column.name) for column in source.columns))
    )
    eligible = typed.where(fn.col(BLOCK) <= fn.lit(cutoff)).dropna(subset=list(source.key))
    newest = (
        eligible.withColumn(_NEWEST, fn.max(BLOCK).over(Window.partitionBy(*source.key)))
        .where(fn.col(BLOCK) == fn.col(_NEWEST))
        .drop(_NEWEST)
    )
    versions = fn.count_distinct(fn.struct(*(fn.col(f"`{name}`") for name in source.values)))
    disagreeing = (
        newest.groupBy(*source.key).agg(versions.alias(_VERSIONS)).where(fn.col(_VERSIONS) > 1)
    )
    if not disagreeing.isEmpty():
        keys = [row.asDict() for row in disagreeing.drop(_VERSIONS).limit(5).collect()]
        raise AsOfConflictError(f"{source.name}: keys disagree within their newest block: {keys}")
    return newest.dropDuplicates(list(source.key))


def feature_values(spark: SparkSession, names: Names, name: str, cutoff: int) -> DataFrame:
    """One sourced feature at the cutoff: its source's key, its block, and its value."""
    feature = SOURCED[name]
    rows = as_of(spark, names.table(feature.source.bronze), feature.source, cutoff)
    keyed = rows.select(
        *(fn.col(f"`{key}`") for key in feature.source.key),
        fn.col(BLOCK),
        fn.col(f"`{feature.column}`").alias(VALUE),
    )
    if feature.shift_hours:
        moved = fn.expr(f"hour_local + INTERVAL {feature.shift_hours} HOURS")
        keyed = keyed.withColumn("hour_local", moved)
    return keyed
