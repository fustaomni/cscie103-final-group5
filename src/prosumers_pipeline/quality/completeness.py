# src/prosumers_pipeline/quality/completeness.py
"""ops_daily_completeness: one row per business date, with its status (B.6, COV-002).

For each business date from the first one silver train holds up to the day before the run: the
slots expected, which are the units the frozen profile (ops_expected_coverage, COV-001) holds in
effect that day times the hours of the local day (23, 24 or 25), and the slots received, which
are those units' on-the-hour rows that carry a target. A date is COMPLETE when every expected
slot is received; short of that it is PROVISIONAL while within the late cutoff and FAILED after
it; a FAILED date completed later is CORRECTED. A date with no row at all is still counted,
because the profile, not the day checked, says what was expected. source_available_at is when
a run first saw rows for the date; last_reconciled_at is the run that wrote the row.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.bronze.manifest import read_pinned
from prosumers_pipeline.gold.tables import COMPLETENESS
from prosumers_pipeline.quality.coverage import EXPECTED_COVERAGE, UNIT, effective_on
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

PROVISIONAL = "PROVISIONAL"
COMPLETE = "COMPLETE"
CORRECTED = "CORRECTED"
FAILED = "FAILED"
# contracts/daily-completeness.toml late_cutoff_days; a proof holds the two equal.
LATE_CUTOFF_DAYS = 2
LOCAL_ZONE = ZoneInfo("Europe/Tallinn")
ROW = (
    "business_date DATE, source_available_at TIMESTAMP, expected_record_count BIGINT, "
    "received_record_count BIGINT, last_reconciled_at TIMESTAMP, status STRING"
)
Completeness = tuple[date, datetime | None, int, int, datetime, str]


def create_completeness(spark: SparkSession, names: Names) -> None:
    """Create ops_daily_completeness when it is missing, its business date required."""
    columns = ROW.replace("business_date DATE", "business_date DATE NOT NULL")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table(COMPLETENESS)} ({columns}) USING DELTA")


def local_day_hours(day: date) -> int:
    """The hours of the local day: 23 when clocks go forward, 25 when they go back, else 24."""
    start = datetime.combine(day, time(), LOCAL_ZONE).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(), LOCAL_ZONE).astimezone(UTC)
    return int((end - start) / timedelta(hours=1))


def status_of(*, received: int, expected: int, previous: str | None, age_days: int) -> str:
    """Complete when every expected slot is received; short of that, judged by the cutoff."""
    if received == expected:
        return CORRECTED if previous in (FAILED, CORRECTED) else COMPLETE
    return PROVISIONAL if age_days <= LATE_CUTOFF_DAYS else FAILED


def _expected(spark: SparkSession, names: Names, days: list[date]) -> dict[date, int]:
    dates = spark.createDataFrame([(day,) for day in days], "business_date DATE")
    profile = spark.table(names.table(EXPECTED_COVERAGE))
    held = dates.join(profile, effective_on(fn.col("business_date")))
    counted = held.groupBy("business_date").agg(fn.countDistinct(*UNIT).alias("units"))
    units = {row["business_date"]: row["units"] for row in counted.collect()}
    return {day: units.get(day, 0) * local_day_hours(day) for day in days}


def _received(
    spark: SparkSession, names: Names, as_of: date, versions: Mapping[str, int] | None
) -> dict[date, int]:
    train = read_pinned(spark, names, TRAIN.silver, versions)
    dated = train.withColumn("business_date", fn.col("hour_local").cast("date"))
    on_the_hour = fn.date_trunc("hour", fn.col("hour_local")) == fn.col("hour_local")
    before = fn.col("business_date") < fn.lit(as_of)
    filled = dated.where(fn.col("target").isNotNull() & on_the_hour & before)
    profile = spark.table(names.table(EXPECTED_COVERAGE))
    held = filled.join(profile, list(UNIT)).where(effective_on(fn.col("business_date")))
    slots = held.groupBy("business_date").agg(
        fn.countDistinct(*UNIT, "hour_local").alias("received")
    )
    return {row["business_date"]: row["received"] for row in slots.collect()}


def completeness_rows(
    spark: SparkSession,
    names: Names,
    *,
    as_of: date,
    reconciled_at: datetime,
    versions: Mapping[str, int] | None = None,
) -> list[Completeness]:
    """One row per business date from silver train's first up to the day before as_of.

    With a version map, silver train is read at the version given for it; when passed None,
    as it is now.
    """
    train = read_pinned(spark, names, TRAIN.silver, versions)
    first = train.agg(fn.min(fn.col("hour_local").cast("date"))).collect()[0][0]
    if first is None:
        return []
    days = [first + timedelta(days=n) for n in range((as_of - first).days)]
    expected = _expected(spark, names, days)
    received = _received(spark, names, as_of, versions)
    held = {row["business_date"]: row for row in spark.table(names.table(COMPLETENESS)).collect()}
    rows: list[Completeness] = []
    for day in days:
        before, got = held.get(day), received.get(day, 0)
        available = before["source_available_at"] if before is not None else None
        if available is None and got:
            available = reconciled_at
        previous = before["status"] if before is not None else None
        age = (as_of - day).days
        status = status_of(received=got, expected=expected[day], previous=previous, age_days=age)
        rows.append((day, available, expected[day], got, reconciled_at, status))
    return rows


def write_completeness(
    spark: SparkSession,
    names: Names,
    *,
    as_of: date,
    reconciled_at: datetime,
    versions: Mapping[str, int] | None = None,
) -> None:
    """Replace ops_daily_completeness with every business date's row as of this run."""
    create_completeness(spark, names)
    rows = completeness_rows(
        spark, names, as_of=as_of, reconciled_at=reconciled_at, versions=versions
    )
    frame = spark.createDataFrame(rows, ROW)
    frame.write.insertInto(names.table(COMPLETENESS), overwrite=True)
