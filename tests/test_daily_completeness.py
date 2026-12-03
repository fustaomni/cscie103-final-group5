# tests/test_daily_completeness.py
"""Check ops_daily_completeness: one row per date that has rows (B.6, in a simpler form)."""

from __future__ import annotations

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.tables import COMPLETENESS
from prosumers_pipeline.quality.completeness import COMPLETE, INCOMPLETE, write_completeness
from prosumers_pipeline.sources import TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def test_a_date_with_a_missing_target_is_incomplete(spark: SparkSession) -> None:
    """Check a full date, a date missing one target, and a date with a row off the hour."""
    # Day 0: two segments, 24 hours each, every target present. Day 1: one segment, 24 hours,
    # the target of one hour missing.
    day_0 = [
        lakehouse.train_row(n, 1.0, product_type=product) for product in (1, 3) for n in range(24)
    ]
    day_1 = [lakehouse.train_row(24 + n, None if n == 3 else 2.0) for n in range(24)]
    # Day 2: one segment with 24 rows that all carry a target, but one of them sits at 05:30
    # and the 05:00 slot has no row: 23 slots are filled.
    off_grid = lakehouse.train_row(53, 3.0) | {"hour_local": "2021-09-03 05:30:00"}
    day_2 = [off_grid if n == 5 else lakehouse.train_row(48 + n, 3.0) for n in range(24)]
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        lakehouse.insert(spark, names.table(TRAIN.silver), [*day_0, *day_1, *day_2])
        write_completeness(spark, names)
        rows = nonempty(spark.table(names.table(COMPLETENESS)).orderBy("local_date").collect())
        found = [
            (str(row["local_date"]), row["expected_slots"], row["received_slots"], row["status"])
            for row in rows
        ]
        assert found == [
            (lakehouse.day(0), 48, 48, COMPLETE),
            (lakehouse.day(1), 24, 23, INCOMPLETE),
            (lakehouse.day(2), 24, 23, INCOMPLETE),
        ], found
