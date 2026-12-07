# src/prosumers_pipeline/features/assemble.py
"""The features table's rows (F.156): one per target hour, every declared feature at the cutoff.

The spine is the target hours the 2-day target lag reaches: the newest local day its shifted hours
fall on, per segment. Every other feature is joined onto that spine from what its source knew at
the cutoff block (contracts/as-of-features.toml), on the keys each source's own contract declares
under [join], every join keeping the target row when nothing matches:
  - client.toml: installed capacity of the client snapshot dated the target day minus two days;
  - electricity_prices.toml: the price of the target's Estonian hour (Equation (1) of sources.py);
  - gas_prices.toml: the gas price dated the target's local day;
  - forecast_weather.toml: the newest temperature forecast for the target's county and hour label,
    which its source clock keeps offset-free, averaged over the county's mapped stations; an
    unmapped point stays out of every county (weather_station_to_county_mapping.toml).
This module writes no table.
"""

from __future__ import annotations

from collections.abc import Sequence

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as fn

from prosumers_pipeline.features.as_of import CALENDAR, SOURCED, VALUE, as_of, feature_values
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import (
    BLOCK,
    CLIENT,
    CORRUPT,
    ELECTRICITY_PRICES,
    FORECAST_WEATHER,
    GAS_PRICES,
    TRAIN,
    WEATHER_STATION_TO_COUNTY_MAPPING,
)

SEGMENT = ("county", "is_business", "product_type", "is_consumption")
HOUR = "hour_local"
_RANK = "_rank"
# client.toml's train_key: a target hour reads the client snapshot of its local date minus 2 days.
CLIENT_LAG_DAYS = 2


class NoForecastError(ValueError):
    """Bronze holds nothing to forecast from: no train block, or no hour the lag reaches."""


def forecast_block(spark: SparkSession, names: Names) -> int:
    """The forecast's cutoff block: the newest block bronze train holds."""
    raw = spark.table(names.table(TRAIN.bronze)).where(fn.col(f"`{CORRUPT}`").isNull())
    newest = raw.agg(fn.max(fn.col(f"`{BLOCK}`").cast("int"))).first()
    if newest is None or newest[0] is None:
        raise NoForecastError(f"{TRAIN.bronze} holds no data block to forecast from")
    return int(newest[0])


def _newest(frame: DataFrame, keys: Sequence[str], order: str) -> DataFrame:
    """Each key's one row with the highest order value."""
    window = Window.partitionBy(*keys).orderBy(fn.col(order).desc())
    ranked = frame.withColumn(_RANK, fn.row_number().over(window))
    return ranked.where(fn.col(_RANK) == 1).drop(_RANK)


def _lag(spark: SparkSession, names: Names, name: str, cutoff: int) -> DataFrame:
    """One target lag on its segment and the hour it is a feature of."""
    values = feature_values(spark, names, name, cutoff)
    return values.select(*SEGMENT, HOUR, fn.col(VALUE).alias(name))


def _temperature(spark: SparkSession, names: Names, cutoff: int) -> DataFrame:
    """The newest forecast temperature per county and forecast hour label, over its stations."""
    mapping = WEATHER_STATION_TO_COUNTY_MAPPING
    stations = as_of(spark, names.table(mapping.bronze), mapping, cutoff).where(
        fn.col("county").isNotNull()
    )
    points = stations.select(
        fn.round("latitude", 1).alias("_lat"),
        fn.round("longitude", 1).alias("_lon"),
        fn.col("county").alias("_weather_county"),
    )
    column = SOURCED["forecast_temperature"].column
    weather = as_of(spark, names.table(FORECAST_WEATHER.bronze), FORECAST_WEATHER, cutoff)
    forecasts = weather.select(
        fn.round("latitude", 1).alias("_lat"),
        fn.round("longitude", 1).alias("_lon"),
        "origin_datetime",
        fn.col("forecast_datetime").alias("_weather_hour"),
        fn.col(column),
    )
    newest = _newest(forecasts, ("_lat", "_lon", "_weather_hour"), "origin_datetime")
    counted = newest.join(points, ["_lat", "_lon"]).groupBy("_weather_county", "_weather_hour")
    return counted.agg(fn.avg(column).alias("forecast_temperature"))


def assemble(spark: SparkSession, names: Names, *, cutoff: int, batch_id: str) -> DataFrame:
    """The batch's features rows: one per target hour, on the predictions grain."""
    lag_2d = _lag(spark, names, "target_lag_2d", cutoff)
    newest_day = lag_2d.agg(fn.max(fn.to_date(HOUR))).first()
    if newest_day is None or newest_day[0] is None:
        raise NoForecastError(f"no target hour is reachable at block {cutoff}")
    rows = lag_2d.where(fn.to_date(HOUR) == fn.lit(newest_day[0]))
    rows = rows.join(_lag(spark, names, "target_lag_7d", cutoff), [*SEGMENT, HOUR], "left")
    capacity = SOURCED["installed_capacity"].column
    client = as_of(spark, names.table(CLIENT.bronze), CLIENT, cutoff).select(
        "county", "is_business", "product_type", fn.col("date").alias("_client_date"), capacity
    )
    keys = ["county", "is_business", "product_type", "_client_date"]
    snapshot = fn.date_sub(fn.to_date(HOUR), CLIENT_LAG_DAYS)
    rows = rows.withColumn("_client_date", snapshot).join(client, keys, "left")
    rows = rows.drop("_client_date")
    electricity = SOURCED["euros_per_mwh"].column
    prices = as_of(
        spark, names.table(ELECTRICITY_PRICES.bronze), ELECTRICITY_PRICES, cutoff
    ).select(fn.col(HOUR).alias("_price_hour"), electricity)
    rows = rows.join(prices, fn.col(HOUR) == fn.col("_price_hour"), "left").drop("_price_hour")
    lowest = SOURCED["lowest_price_per_mwh"].column
    gas = as_of(spark, names.table(GAS_PRICES.bronze), GAS_PRICES, cutoff).select(
        fn.col("forecast_date").alias("_gas_date"), lowest
    )
    rows = rows.join(gas, fn.to_date(HOUR) == fn.col("_gas_date"), "left").drop("_gas_date")
    weather = _temperature(spark, names, cutoff)
    at_hour = (fn.col("county") == fn.col("_weather_county")) & (
        fn.col(HOUR) == fn.col("_weather_hour")
    )
    rows = rows.join(weather, at_hour, "left").drop("_weather_county", "_weather_hour")
    return rows.select(
        "county",
        (fn.col("is_business") == 1).alias("is_business"),
        "product_type",
        (fn.col("is_consumption") == 1).alias("is_consumption"),
        fn.col(HOUR).alias("datetime"),
        fn.lit(batch_id).alias("batch_id"),
        fn.lit(cutoff).cast("int").alias(BLOCK),
        fn.col("target_lag_2d"),
        fn.col("target_lag_7d"),
        fn.col(capacity).alias("installed_capacity"),
        fn.col(electricity).alias("euros_per_mwh"),
        fn.col(lowest).alias("lowest_price_per_mwh"),
        fn.col("forecast_temperature"),
        fn.expr(CALENDAR["hour_of_day"]).cast("int").alias("hour_of_day"),
    )
