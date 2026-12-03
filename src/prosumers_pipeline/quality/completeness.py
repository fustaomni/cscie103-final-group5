# src/prosumers_pipeline/quality/completeness.py
"""ops_daily_completeness: one row per local date that has rows (B.6, in a simpler form).

The plan's B.6 asks for four statuses, PROVISIONAL, COMPLETE, CORRECTED and FAILED. This
module writes two, COMPLETE and INCOMPLETE, so it does not complete B.6.

For each date: the number of (segment, direction, hour) slots expected, the number that carry
a target, and a status. Expected is 24 times the number of segment and direction pairs that
have any row that date. Received counts the distinct slots that start on the hour and carry a
target, so a row off the hourly grid never fills a slot. A date is COMPLETE when every
expected slot carries a target, and INCOMPLETE otherwise.

A segment that is missing for a whole date is not noticed, and a date with no row at all
gets no row here.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.tables import COMPLETENESS
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

COMPLETE = "COMPLETE"
INCOMPLETE = "INCOMPLETE"
HOURS_PER_DAY = 24
SEGMENT_AND_DIRECTION = ("county", "is_business", "product_type", "is_consumption")


def create_completeness(spark: SparkSession, names: Names) -> None:
    """Create ops_daily_completeness when it is missing."""
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {names.table(COMPLETENESS)} (local_date DATE NOT NULL, "
        "expected_slots BIGINT, received_slots BIGINT, status STRING) USING DELTA"
    )


def completeness_rows(train: DataFrame) -> DataFrame:
    """One row per local date of silver train, with its expected and received slots."""
    dated = train.withColumn("local_date", fn.col("hour_local").cast("date"))
    on_the_hour = fn.date_trunc("hour", fn.col("hour_local")) == fn.col("hour_local")
    filled = fn.when(fn.col("target").isNotNull() & on_the_hour, fn.struct(*TRAIN.key))
    counted = dated.groupBy("local_date").agg(
        (fn.countDistinct(*SEGMENT_AND_DIRECTION) * HOURS_PER_DAY).alias("expected_slots"),
        fn.countDistinct(filled).alias("received_slots"),
    )
    complete = fn.col("received_slots") == fn.col("expected_slots")
    return counted.withColumn("status", fn.when(complete, COMPLETE).otherwise(INCOMPLETE))


def write_completeness(spark: SparkSession, names: Names) -> None:
    """Replace ops_daily_completeness with the rows of the dates silver train holds now."""
    create_completeness(spark, names)
    rows = completeness_rows(spark.table(names.table(TRAIN.silver)))
    rows.select("local_date", "expected_slots", "received_slots", "status").write.insertInto(
        names.table(COMPLETENESS), overwrite=True
    )
