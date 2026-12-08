# src/prosumers_pipeline/quality/joins.py
"""The checks on the two joins gold reads: train to prices, and train to gas prices (B.5).

Both joins are LEFT and keep the train row when nothing matches. Each passes the five checks
of PDF p.6: the row count is the train row count; the unmatched train rows are within the
declared limit; no key is duplicated on the price or the gas side; the output grain is
unique; and the energy total is unchanged by the join.

The unmatched limit has two forms. When silver train holds the row count of the full load,
the two counts are asserted exactly. A daily run holds only part of the files, so it asserts
a span rule; the span rule is asserted on the full load as well, and the report of each join
names the rule that decided it. The span rule: inside the span of the loaded price hours, the
only train hours without a price are 03:00 on the spring clock-change dates; inside the span
of the loaded gas dates, no date is without a gas price. Rows outside either span are counted
and reported, not refused.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from pyspark.sql import Column as SparkColumn
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.bronze.manifest import read_pinned
from prosumers_pipeline.gold.extension import within_tolerance
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import ELECTRICITY_PRICES, GAS_PRICES, TRAIN

# The counts on the full load of the 7 files. The run in the dev schema on 2026-12-02 gave
# the same three numbers.
FULL_LOAD_TRAIN_ROWS = 2_018_352
FULL_LOAD_WITHOUT_PRICE = 3_378
FULL_LOAD_WITHOUT_GAS = 3_120


class JoinCheckError(Exception):
    """A join gold reads broke one of its five checks."""


@dataclass(frozen=True)
class JoinReport:
    """What one join did to the train rows."""

    join: str
    train_rows: int
    joined_rows: int
    unmatched_rows: int
    unmatched_inside_span: int
    unmatched_outside_span: int
    rule: str = "span"


def _spring_clock_change_hour(hour: SparkColumn) -> SparkColumn:
    """True for 03:00 on the last Sunday of March, the hour the Estonian clock skips."""
    day = hour.cast("date")
    last_sunday = (fn.month(day) == 3) & (fn.weekday(day) == 6) & (fn.dayofmonth(day) >= 25)
    return last_sunday & (fn.hour(hour) == 3)


def _checked(
    join: str,
    train: DataFrame,
    other: DataFrame,
    on: SparkColumn,
    other_key: str,
    expected: SparkColumn,
) -> JoinReport:
    """Run the five checks on one LEFT join and return its counts."""
    train_rows = train.count()
    duplicated = other.groupBy(other_key).count().filter(fn.col("count") > 1).count()
    if duplicated:
        raise JoinCheckError(f"{join}: {duplicated} keys are duplicated on the {other_key} side")
    joined = train.join(other, on, "left")
    joined_rows = joined.count()
    if joined_rows != train_rows:
        raise JoinCheckError(f"{join}: {joined_rows} rows after the join, {train_rows} before")
    grain = joined.groupBy(*TRAIN.key).count().filter(fn.col("count") > 1).count()
    if grain:
        raise JoinCheckError(f"{join}: {grain} keys appear more than once after the join")
    for direction in (0, 1):
        before = train.filter(fn.col("is_consumption") == direction).agg(fn.sum("target")).first()
        after = joined.filter(fn.col("is_consumption") == direction).agg(fn.sum("target")).first()
        if before is None or after is None or not within_tolerance(before[0], after[0]):
            raise JoinCheckError(f"{join}: the energy total of direction {direction} changed")
    span = other.agg(fn.min(other_key).alias("first"), fn.max(other_key).alias("last"))
    unmatched = joined.filter(fn.col(other_key).isNull()).crossJoin(fn.broadcast(span))
    inside = fn.col("probe").between(fn.col("first"), fn.col("last"))
    counts = unmatched.agg(
        fn.count(fn.lit(1)).alias("all"),
        fn.coalesce(fn.sum((inside & ~expected).cast("int")), fn.lit(0)).alias("unexpected"),
        fn.coalesce(fn.sum(inside.cast("int")), fn.lit(0)).alias("inside"),
    ).first()
    if counts is None:
        raise JoinCheckError(f"{join}: the unmatched rows could not be counted")
    if counts["unexpected"]:
        raise JoinCheckError(
            f"{join}: {counts['unexpected']} train rows inside the loaded span have no match"
        )
    return JoinReport(
        join=join,
        train_rows=train_rows,
        joined_rows=joined_rows,
        unmatched_rows=int(counts["all"]),
        unmatched_inside_span=int(counts["inside"]),
        unmatched_outside_span=int(counts["all"]) - int(counts["inside"]),
    )


def check_joins(
    spark: SparkSession, names: Names, versions: Mapping[str, int] | None = None
) -> tuple[JoinReport, JoinReport]:
    """Run the five checks on both joins, and the exact counts when train has the row count
    of the reference full load.

    With a version map, the three silver tables are read at the versions given for them (the
    dispositions task takes them from the manifest selected by the configured run_id in that
    namespace); when passed None, as they are now.
    """
    train = read_pinned(spark, names, TRAIN.silver, versions)
    prices = read_pinned(spark, names, ELECTRICITY_PRICES.silver, versions).select(
        fn.col("hour_local").alias("price_hour")
    )
    gas = read_pinned(spark, names, GAS_PRICES.silver, versions).select(
        fn.col("forecast_date").alias("gas_date")
    )
    by_hour = train.withColumn("probe", fn.col("hour_local"))
    by_date = train.withColumn("probe", fn.col("hour_local").cast("date"))
    price_report = _checked(
        "train to prices",
        by_hour,
        prices,
        fn.col("probe") == fn.col("price_hour"),
        "price_hour",
        _spring_clock_change_hour(fn.col("probe")),
    )
    gas_report = _checked(
        "train to gas",
        by_date,
        gas,
        fn.col("probe") == fn.col("gas_date"),
        "gas_date",
        fn.lit(False),
    )
    if price_report.train_rows != FULL_LOAD_TRAIN_ROWS:
        return price_report, gas_report
    observed = (price_report.unmatched_rows, gas_report.unmatched_rows)
    if observed != (FULL_LOAD_WITHOUT_PRICE, FULL_LOAD_WITHOUT_GAS):
        raise JoinCheckError(
            f"full load: {observed} train rows without a price and without a gas price; "
            f"expected {(FULL_LOAD_WITHOUT_PRICE, FULL_LOAD_WITHOUT_GAS)}"
        )
    return replace(price_report, rule="exact"), replace(gas_report, rule="exact")
