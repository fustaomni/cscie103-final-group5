# src/prosumers_pipeline/quality/coverage.py
"""ops_expected_coverage: the frozen expected-coverage profile COV-001 declares (B.109).

Built once from the training period: one row per (county, is_business, product_type,
is_consumption) unit seen in silver train up to the training end, effective from the unit's
first local date. A row is only ever appended, or closed by setting its valid_to; nothing else
on it changes. A rebuild over the same training period inserts nothing, so the expected units
of any past day are read from the profile and never recomputed from the day checked. valid_to
is exclusive: a unit closed on a day is no longer expected on that day.
"""

from __future__ import annotations

from datetime import date, timedelta

from delta.tables import DeltaTable
from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

EXPECTED_COVERAGE = "ops_expected_coverage"
UNIT = ("county", "is_business", "product_type", "is_consumption")
# contracts/temporal-split.toml (ML-003): validation is the 4 weeks before test and test is the
# final 8, so the training period ends 12 weeks before silver train's last day. A proof holds
# these equal to the contract, so the profile and the model agree on the training period.
VALIDATION_WEEKS = 4
TEST_WEEKS = 8
PROFILE_VERSION = 1


class CoverageError(ValueError):
    """A change the frozen profile refuses: it is only appended or closed."""


def create_profile(spark: SparkSession, names: Names) -> None:
    """Create ops_expected_coverage when it is missing."""
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {names.table(EXPECTED_COVERAGE)} (county INT NOT NULL, "
        "is_business INT NOT NULL, product_type INT NOT NULL, is_consumption INT NOT NULL, "
        "valid_from DATE NOT NULL, valid_to DATE, profile_version INT NOT NULL) USING DELTA"
    )


def build_profile(spark: SparkSession, names: Names, *, training_end: date, version: int) -> int:
    """Append each training-period unit the profile does not hold yet, and say how many."""
    create_profile(spark, names)
    units = (
        spark.table(names.table(TRAIN.silver))
        .withColumn("local_date", fn.col("hour_local").cast("date"))
        .where(fn.col("local_date") <= fn.lit(training_end))
        .groupBy(*UNIT)
        .agg(fn.min("local_date").alias("valid_from"))
        .withColumn("valid_to", fn.lit(None).cast("date"))
        .withColumn("profile_version", fn.lit(version))
    )
    table = names.table(EXPECTED_COVERAGE)
    before = spark.table(table).count()
    on = " AND ".join(f"p.`{name}` = u.`{name}`" for name in (*UNIT, "profile_version"))
    merge = DeltaTable.forName(spark, table).alias("p").merge(units.alias("u"), on)
    merge.whenNotMatchedInsertAll().execute()
    return spark.table(table).count() - before


def training_end(last_day: date) -> date:
    """The training period's last day: before validation's weeks and test's final weeks."""
    return last_day - timedelta(weeks=VALIDATION_WEEKS + TEST_WEEKS)


def build_once(spark: SparkSession, names: Names) -> int:
    """Build the profile from the training period unless it is built already, and say how many.

    F.210: COV-001 builds the profile once. A profile that already holds rows of its version is
    left as it is, so a later run whose silver train ends later never appends a unit effective
    on a day already checked. With no silver train yet there is no training period to build from.
    """
    create_profile(spark, names)
    profile = spark.table(names.table(EXPECTED_COVERAGE))
    if profile.where(fn.col("profile_version") == fn.lit(PROFILE_VERSION)).limit(1).count():
        return 0
    train = spark.table(names.table(TRAIN.silver))
    last = train.agg(fn.max(fn.col("hour_local").cast("date"))).collect()[0][0]
    if last is None:
        return 0
    return build_profile(spark, names, training_end=training_end(last), version=PROFILE_VERSION)


def close_unit(
    spark: SparkSession, names: Names, unit: dict[str, int], *, valid_to: date, version: int
) -> None:
    """Close one open unit at valid_to; closing it again at the same day changes nothing."""
    table = names.table(EXPECTED_COVERAGE)
    match = fn.col("profile_version") == fn.lit(version)
    for name in UNIT:
        match = match & (fn.col(name) == fn.lit(unit[name]))
    rows = spark.table(table).where(match).collect()
    if len(rows) != 1:
        raise CoverageError(f"the profile holds {len(rows)} rows for {unit}, not one")
    held = rows[0]
    if held["valid_to"] is not None:
        if held["valid_to"] == valid_to:
            return
        raise CoverageError(f"{unit} is already closed at {held['valid_to']}")
    if valid_to <= held["valid_from"]:
        raise CoverageError(f"{unit} cannot close at {valid_to}, before it is effective")
    open_row = match & fn.col("valid_to").isNull()
    DeltaTable.forName(spark, table).update(condition=open_row, set={"valid_to": fn.lit(valid_to)})


def effective_on(day: Column) -> Column:
    """A profile row is in effect on day: effective on or before it, not closed by it."""
    effective = fn.col("valid_from") <= day
    still_open = fn.col("valid_to").isNull() | (fn.col("valid_to") > day)
    return effective & still_open


def expected_units(spark: SparkSession, names: Names, day: date) -> DataFrame:
    """The units the profile expects on day: the rows in effect on it."""
    profile = spark.table(names.table(EXPECTED_COVERAGE))
    return profile.where(effective_on(fn.lit(day))).select(*UNIT)
