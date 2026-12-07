# src/prosumers_pipeline/gold/imbalance.py
"""E.7: next-day imbalance risk by county, from the forecasts the score task wrote.

Imbalance is predicted production minus predicted consumption over a county's target day:
positive, the county is forecast to export; negative, to import. A county-day whose forecasts
lack either direction has no imbalance to report, so it is left out rather than read as zero.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as fn

KEY = ("county", "target_date")


def _direction(*, consumption: bool) -> Column:
    """The forecast where the row is of this direction, null otherwise."""
    return fn.when(fn.col("is_consumption") == fn.lit(consumption), fn.col("forecast_kwh"))


def imbalance_risk(forecasts: DataFrame) -> DataFrame:
    """One row per county and target day: production, consumption and their difference."""
    by_day = forecasts.withColumn("target_date", fn.to_date("datetime"))
    totals = by_day.groupBy(*KEY).agg(
        fn.sum(_direction(consumption=False)).alias("production_kwh"),
        fn.sum(_direction(consumption=True)).alias("consumption_kwh"),
    )
    both = fn.col("production_kwh").isNotNull() & fn.col("consumption_kwh").isNotNull()
    imbalance = fn.col("production_kwh") - fn.col("consumption_kwh")
    return totals.where(both).withColumn("imbalance_kwh", imbalance)
