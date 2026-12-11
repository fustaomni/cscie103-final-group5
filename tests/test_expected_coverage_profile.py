# tests/test_expected_coverage_profile.py
"""The frozen expected-coverage profile is built once, and only appended or closed (B.109)."""

from __future__ import annotations

from datetime import date

import lakehouse
import pytest
from pyspark.sql import SparkSession

from prosumers_pipeline.quality.coverage import (
    EXPECTED_COVERAGE,
    CoverageError,
    build_once,
    build_profile,
    close_unit,
    expected_units,
)
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

UNIT_A = {"county": 0, "is_business": 0, "product_type": 1, "is_consumption": 1}


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _day(n: int) -> date:
    """The n-th day of the made-up data as a date."""
    return date.fromisoformat(lakehouse.day(n))


def _land(spark: SparkSession, names: Names) -> None:
    """Two units on days 0 and 1, and a third that first appears on day 3."""
    units = ((0, 1), (1, 3))
    rows = [
        lakehouse.train_row(n, 1.0, county=county, product_type=product)
        for county, product in units
        for n in (0, 24)
    ]
    rows.append(lakehouse.train_row(72, 1.0, county=0, product_type=3))
    lakehouse.insert(spark, names.table(TRAIN.silver), rows)


def _rows(spark: SparkSession, names: Names) -> list[tuple[object, ...]]:
    """Every profile row, in unit order."""
    table = spark.table(names.table(EXPECTED_COVERAGE)).orderBy("county", "product_type")
    return [tuple(row) for row in table.collect()]


def test_the_profile_is_built_once_and_a_rebuild_changes_no_row(spark: SparkSession) -> None:
    """COV-001: a rebuild over the same training period inserts nothing and changes nothing."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _land(spark, names)
        assert build_profile(spark, names, training_end=_day(1), version=1) == 2
        built = _rows(spark, names)
        assert built == [
            (0, 0, 1, 1, _day(0), None, 1),
            (1, 0, 3, 1, _day(0), None, 1),
        ], built
        assert build_profile(spark, names, training_end=_day(1), version=1) == 0
        assert _rows(spark, names) == built
        # The unit first seen on day 3 is outside the training period, so it is not expected.
        expected = expected_units(spark, names, _day(3)).count()
        assert expected == 2, expected


def test_a_unit_is_closed_with_valid_to_never_updated_in_place(spark: SparkSession) -> None:
    """COV-001: closing sets valid_to alone; a second close or an earlier one is refused."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _land(spark, names)
        build_profile(spark, names, training_end=_day(1), version=1)
        close_unit(spark, names, UNIT_A, valid_to=_day(5), version=1)
        closed = _rows(spark, names)
        assert closed == [
            (0, 0, 1, 1, _day(0), _day(5), 1),
            (1, 0, 3, 1, _day(0), None, 1),
        ], closed
        close_unit(spark, names, UNIT_A, valid_to=_day(5), version=1)
        assert _rows(spark, names) == closed
        with pytest.raises(CoverageError):
            close_unit(spark, names, UNIT_A, valid_to=_day(6), version=1)
        assert expected_units(spark, names, _day(4)).count() == 2
        assert expected_units(spark, names, _day(5)).count() == 1


def test_the_profile_is_built_once_from_the_training_period(spark: SparkSession) -> None:
    """F.210: built from silver train up to 12 weeks before its last day, then never again."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        rows = [
            lakehouse.train_row(0, 1.0, county=0, product_type=1),
            lakehouse.train_row(2400, 1.0, county=1, product_type=3),
        ]
        lakehouse.insert(spark, names.table(TRAIN.silver), rows)
        # The unit first seen on day 100 is after the training end, day 16, so it is not built.
        assert build_once(spark, names) == 1
        built = _rows(spark, names)
        later = [lakehouse.train_row(24, 1.0, county=2, product_type=1)]
        lakehouse.insert(spark, names.table(TRAIN.silver), later)
        assert build_once(spark, names) == 0
        assert _rows(spark, names) == built
