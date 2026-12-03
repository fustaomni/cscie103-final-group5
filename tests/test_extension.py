# tests/test_extension.py
"""Check gold_energy_price_hourly, the table the design was extended with (B.10).

Adding the table must leave every existing gold table as it was, and its rows must follow
the worked example of PDF p.8 once that example has gone through the fact.
"""

from __future__ import annotations

import lakehouse
import pytest
from delta.tables import DeltaTable
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.extension import (
    TotalsDifferError,
    check_totals,
    merge_extension,
    within_tolerance,
)
from prosumers_pipeline.gold.fact import MergeCounts, merge_fact
from prosumers_pipeline.gold.report import publish, stage_report
from prosumers_pipeline.gold.tables import EXTENSION, GOLD_TABLES
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import BLOCK, ELECTRICITY_PRICES, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _step(spark: SparkSession, names: Names, rows: list[dict[str, object]]) -> MergeCounts:
    """Put the rows in silver, run the fact MERGE, then the extension MERGE and its check."""
    lakehouse.replace_rows(spark, names.table(TRAIN.silver), rows)
    merge_fact(spark, names, "m")
    counts = merge_extension(spark, names)
    check_totals(spark, names)
    return counts


def _total(spark: SparkSession, names: Names) -> list[tuple[int, str, float, float, str]]:
    """Each row of the extension: county, hour, energy, price, county name."""
    rows = spark.table(names.table(EXTENSION)).orderBy("county", "hour_local").collect()
    return [
        (
            row["county"],
            str(row["hour_local"]),
            row["energy_kwh"],
            row["electricity_price_eur_mwh"],
            row["county_name"],
        )
        for row in rows
    ]


def test_the_extension_follows_the_worked_example(spark: SparkSession) -> None:
    """Check the four totals of the worked example: 100, 150, 170, 170."""
    record_a = lakehouse.train_row(1, 100.0, product_type=1)
    record_b = lakehouse.train_row(1, 50.0, product_type=3)
    corrected = record_a | {"target": 120.0, BLOCK: 2}
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        lakehouse.insert(
            spark, names.table(ELECTRICITY_PRICES.silver), [lakehouse.price_row(1, 41.0)]
        )
        steps = (
            ([record_a], MergeCounts(1, 0, 0), 100.0),
            ([record_a, record_b], MergeCounts(0, 1, 0), 150.0),
            ([corrected, record_b], MergeCounts(0, 1, 0), 170.0),
            ([corrected, record_b], MergeCounts(0, 0, 0), 170.0),
        )
        for rows, expected, total in nonempty(steps):
            assert _step(spark, names, rows) == expected, total
            # One row sums the two segments, carries the hour's one price and the county's name.
            assert _total(spark, names) == [(0, lakehouse.hour(1), total, 41.0, "HARJUMAA")]
        # A county-hour with no fact row left is deleted.
        assert _step(spark, names, [lakehouse.train_row(2, 5.0)]) == MergeCounts(1, 0, 1)


def test_a_new_gold_table_leaves_every_existing_fingerprint_unchanged(spark: SparkSession) -> None:
    """Check that building the extension changes no row and writes no commit elsewhere."""
    others = [table for table in GOLD_TABLES if table != EXTENSION]

    def fingerprints(names: Names) -> dict[str, tuple[int, int]]:
        """The row hash sum and the number of commits of every other gold table."""
        found = {}
        for table in nonempty(others):
            rows = spark.table(names.table(table)).collect()
            commits = DeltaTable.forName(spark, names.table(table)).history().count()
            found[table] = (sum(hash(tuple(row)) for row in rows), commits)
        return found

    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        rows = [lakehouse.train_row(n, 10.0 + n, county=n % 2) for n in range(4)]
        lakehouse.replace_rows(spark, names.table(TRAIN.silver), rows)
        merge_fact(spark, names, "m1")
        stage_report(spark, names)
        publish(spark, names)
        before = fingerprints(names)
        assert merge_extension(spark, names) == MergeCounts(4, 0, 0)
        check_totals(spark, names)
        assert fingerprints(names) == before


def test_a_total_that_differs_from_the_fact_stops_the_task(spark: SparkSession) -> None:
    """Check the comparison after the MERGE: a moved key, a changed sum and a missing row."""
    assert within_tolerance(89_796_238.482, 89_796_238.482 + 1e-3)
    assert not within_tolerance(100.0, 100.001)
    assert within_tolerance(None, None)
    assert not within_tolerance(None, 0.0)
    # NaN and the infinities pass silver: the same one on both sides is the same total.
    assert within_tolerance(float("nan"), float("nan"))
    assert within_tolerance(float("inf"), float("inf"))
    assert not within_tolerance(float("inf"), float("-inf"))
    assert not within_tolerance(float("nan"), 1.0)
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        assert _step(spark, names, [lakehouse.train_row(n, 10.0) for n in range(3)]).inserted == 3
        extension = DeltaTable.forName(spark, names.table(EXTENSION))
        first_hour = f"hour_local = TIMESTAMP_NTZ'{lakehouse.hour(0)}'"
        # A row moved to another county: the count and the total stay, the keys differ.
        extension.update(condition=first_hour, set={"county": "1"})
        with pytest.raises(TotalsDifferError, match="lacks 1 county-hours"):
            check_totals(spark, names)
        extension.update(condition=first_hour, set={"county": "0"})
        check_totals(spark, names)
        extension.update(condition="energy_kwh = 10.0", set={"energy_kwh": "energy_kwh + 1"})
        with pytest.raises(TotalsDifferError, match="is_consumption=True"):
            check_totals(spark, names)
        extension.delete(first_hour)
        with pytest.raises(TotalsDifferError, match="county-hours"):
            check_totals(spark, names)


def test_the_energy_of_a_county_hour_is_added_in_one_fixed_order(spark: SparkSession) -> None:
    """Check that the sum does not depend on the order in which the fact holds the segments.

    0.1 + 0.2 + 0.3 is 0.6000000000000001 when added from the left and 0.6 from the right.
    Whatever order the rows are written in, the extension must give the left-to-right sum over
    product types 0, 1, 2, and a rerun must rewrite nothing.
    """
    values = {0: 0.1, 1: 0.2, 2: 0.3}
    in_key_order = (values[0] + values[1]) + values[2]
    assert in_key_order != values[0] + (values[1] + values[2])
    for order in nonempty(((0, 1, 2), (2, 1, 0), (1, 2, 0))):
        with lakehouse.schema(spark) as names:
            lakehouse.prepare_gold(spark, names)
            rows = [
                lakehouse.train_row(1, values[product], product_type=product) for product in order
            ]
            assert _step(spark, names, rows) == MergeCounts(1, 0, 0), order
            assert [row[2] for row in _total(spark, names)] == [in_key_order], order
            assert merge_extension(spark, names).unchanged, order
