# src/prosumers_pipeline/gold/extension.py
"""Gold: gold_energy_price_hourly, the aggregate the design was extended with (B.10).

One row per county, direction and hour: the SUM of the fact's energy over the segments of
that county-hour, the hour's one electricity price, and the county's name. It is written by
its own MERGE from the fact and reads no silver table, so adding it changes no other table.
A county-hour with no fact row left is deleted.

After the MERGE the task compares the table's total with the fact's, one direction at a time,
and fails on a difference (the two-part rule of PDF p.10: keys and counts exactly, a DOUBLE
sum within a relative tolerance).
"""

from __future__ import annotations

import math

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.fact import MergeCounts, last_version, merge_counts
from prosumers_pipeline.gold.tables import DIM_COUNTY, EXTENSION, FACT
from prosumers_pipeline.runtime import Names, log, session, settings

KEY = ("county", "is_consumption", "hour_local")
COLUMNS = (*KEY, "local_date", "county_name", "energy_kwh", "electricity_price_eur_mwh")
TOLERANCE = 1e-9
# The energy of a county-hour, added in a fixed order: by is_business, then product_type.
# SUM adds DOUBLE values in whatever order the rows arrive, and the last digits of the result
# depend on that order. On the full load a plain SUM gave 10,770 county-hours another last
# digit on an unchanged rerun, and the MERGE rewrote them. Added in one order, the same rows
# always give the same value. As with SUM, a NULL is skipped and only NULLs give NULL.
ORDERED_ENERGY_SUM = (
    "aggregate(array_sort(collect_list(struct(is_business, product_type, energy_kwh))), "
    "CAST(NULL AS DOUBLE), (total, segment) -> CASE WHEN segment.energy_kwh IS NULL THEN total "
    "WHEN total IS NULL THEN segment.energy_kwh ELSE total + segment.energy_kwh END)"
)


class TotalsDifferError(Exception):
    """A total that was computed again does not equal the total it was computed from."""


def within_tolerance(one: float | None, other: float | None) -> bool:
    """True when two DOUBLE sums agree: |a - b| <= 1e-9 x max(|a|, |b|, 1 kWh) (PDF p.10)."""
    if one is None or other is None:
        return one is None and other is None
    # NaN and the infinities pass silver (they parse as numbers). A sum that holds one is
    # that value on both sides, and it is the same total, not a difference.
    if math.isnan(one) or math.isnan(other):
        return math.isnan(one) and math.isnan(other)
    if math.isinf(one) or math.isinf(other):
        return one == other
    return abs(one - other) <= TOLERANCE * max(abs(one), abs(other), 1.0)


def extension_rows(spark: SparkSession, names: Names) -> DataFrame:
    """The rows the table should hold now, computed from the fact."""
    counties = spark.table(names.table(DIM_COUNTY)).select(
        fn.col("county").alias("dim_county"), "county_name"
    )
    summed = (
        spark.table(names.table(FACT))
        .groupBy(*KEY)
        .agg(
            fn.min("local_date").alias("local_date"),
            fn.expr(ORDERED_ENERGY_SUM).alias("energy_kwh"),
            # The price is one value per hour, so every segment of the county-hour carries
            # the same one: MAX picks it and never adds prices.
            fn.max("electricity_price_eur_mwh").alias("electricity_price_eur_mwh"),
        )
    )
    return summed.join(counties, fn.col("county") == fn.col("dim_county"), "left").select(*COLUMNS)


def merge_extension(spark: SparkSession, names: Names) -> MergeCounts:
    """Bring gold_energy_price_hourly to what the fact holds now."""
    table = names.table(EXTENSION)
    before = last_version(spark, table)
    changed = [name for name in COLUMNS if name not in KEY]
    same = " AND ".join(f"x.{name} <=> s.{name}" for name in changed)
    (
        DeltaTable.forName(spark, table)
        .alias("x")
        .merge(
            extension_rows(spark, names).alias("s"),
            " AND ".join(f"x.{name} = s.{name}" for name in KEY),
        )
        .whenMatchedUpdate(condition=f"NOT ({same})", set={name: f"s.{name}" for name in changed})
        .whenNotMatchedInsert(values={name: f"s.{name}" for name in COLUMNS})
        .whenNotMatchedBySourceDelete()
        .execute()
    )
    return merge_counts(spark, table, before)


def _totals(frame: DataFrame) -> dict[bool, float | None]:
    """The energy total of each direction."""
    rows = frame.groupBy("is_consumption").agg(fn.sum("energy_kwh").alias("total")).collect()
    return {bool(row["is_consumption"]): row["total"] for row in rows}


def check_totals(spark: SparkSession, names: Names) -> None:
    """Stop unless the table has the fact's county-hours, each once, and its energy totals."""
    fact = spark.table(names.table(FACT))
    extension = spark.table(names.table(EXTENSION))
    county_hours = fact.select(*KEY).distinct()
    held = extension.select(*KEY)
    missing, extra = county_hours.exceptAll(held).count(), held.exceptAll(county_hours).count()
    if missing or extra:
        raise TotalsDifferError(
            f"{EXTENSION} lacks {missing} county-hours of the fact and holds {extra} that the "
            "fact does not have, or holds twice"
        )
    of_fact, of_extension = _totals(fact), _totals(extension)
    for direction in sorted(of_fact.keys() | of_extension.keys()):
        if not within_tolerance(of_fact.get(direction), of_extension.get(direction)):
            raise TotalsDifferError(
                f"is_consumption={direction}: the fact sums to {of_fact.get(direction)} kWh, "
                f"{EXTENSION} to {of_extension.get(direction)} kWh"
            )


def main() -> None:
    """The gold_energy_price entry point: the MERGE, then the total check.

    The daily job runs it as the task gold_energy_price, after reconcile and before refresh
    (B.10; resources/daily_job.yml and contracts/job-dag.toml).
    """
    spark, known = session(), settings()
    counts = merge_extension(spark, known.names)
    check_totals(spark, known.names)
    log(
        f"{EXTENSION}: inserted {counts.inserted}, updated {counts.updated}, "
        f"deleted {counts.deleted}; totals equal the fact's"
    )
