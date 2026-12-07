# tests/test_daily_completeness.py
"""ops_daily_completeness: one row per business date, judged against the profile (B.6).

The Spark proofs start a local Spark session and write Delta tables, which takes minutes; the
default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import lakehouse
import pytest
from pyspark.sql import SparkSession

import daily_completeness
import expected_coverage
from nonvacuous import nonempty
from prosumers_pipeline.gold.tables import COMPLETENESS
from prosumers_pipeline.quality.completeness import (
    COMPLETE,
    CORRECTED,
    FAILED,
    LATE_CUTOFF_DAYS,
    PROVISIONAL,
    local_day_hours,
    write_completeness,
)
from prosumers_pipeline.quality.coverage import build_profile
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _day(n: int) -> date:
    """The n-th day of the made-up data as a date."""
    return date.fromisoformat(lakehouse.day(n))


def _states(spark: SparkSession, names: Names) -> dict[date, tuple[object, ...]]:
    """Each business date's expected, received, status and first availability."""
    rows = nonempty(spark.table(names.table(COMPLETENESS)).collect())
    return {
        row["business_date"]: (
            row["expected_record_count"],
            row["received_record_count"],
            row["status"],
            row["source_available_at"],
        )
        for row in rows
    }


def test_the_late_cutoff_is_the_declared_one() -> None:
    """The cutoff the job applies is the one COV-002 declares."""
    assert daily_completeness.observe().late_cutoff_days == LATE_CUTOFF_DAYS


def test_a_local_day_has_the_declared_hours() -> None:
    """Tallinn's spring-forward day has 23 hours, its fall-back day 25, any other 24."""
    found = [local_day_hours(date(2021, 3, 28)), local_day_hours(date(2021, 9, 1))]
    found.append(local_day_hours(date(2021, 10, 31)))
    assert found == [23, 24, 25], found
    assert set(found) == set(expected_coverage.observe().local_day_hours), found


@pytest.mark.spark
def test_a_missing_observation_is_provisional_then_failed_and_a_correction_is_corrected(
    spark: SparkSession,
) -> None:
    """A short day is PROVISIONAL, then FAILED past the cutoff, then CORRECTED once filled."""
    whole = [lakehouse.train_row(n, 1.0) for n in range(24)]
    short = [lakehouse.train_row(24 + n, 2.0) for n in range(24) if n != 3]
    first, second, third = _day(0), _day(1), _day(2)
    hours = local_day_hours(second)
    runs = (
        second + timedelta(days=1),
        second + timedelta(days=LATE_CUTOFF_DAYS + 1),
        second + timedelta(days=LATE_CUTOFF_DAYS + 2),
    )
    seen: list[dict[date, tuple[object, ...]]] = []
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        lakehouse.insert(spark, names.table(TRAIN.silver), [*whole, *short])
        assert build_profile(spark, names, training_end=second, version=1) == 1
        for n, as_of in enumerate(runs):
            if n == len(runs) - 1:
                late = [lakehouse.train_row(27, 2.0)]
                lakehouse.insert(spark, names.table(TRAIN.silver), late)
            stamp = datetime(2026, 12, 6, n, tzinfo=UTC)
            write_completeness(spark, names, as_of=as_of, reconciled_at=stamp)
            seen.append(_states(spark, names))
    provisional, failed, corrected = seen
    assert provisional[first][:3] == (local_day_hours(first), local_day_hours(first), COMPLETE)
    assert provisional[second][:3] == (hours, hours - 1, PROVISIONAL), provisional
    assert failed[second][:3] == (hours, hours - 1, FAILED), failed
    assert corrected[second][:3] == (hours, hours, CORRECTED), corrected
    assert corrected[first][2] == COMPLETE, corrected
    assert corrected[third][1:3] == (0, FAILED), corrected
    assert provisional[second][3] is not None, provisional
    assert corrected[second][3] == provisional[second][3], (provisional, corrected)


@pytest.mark.spark
def test_a_date_with_a_missing_target_is_incomplete(spark: SparkSession) -> None:
    """A date missing a target, or with a row off the hour, is not COMPLETE: it is PROVISIONAL."""
    day_0 = [lakehouse.train_row(n, 1.0) for n in range(24)]
    day_1 = [lakehouse.train_row(24 + n, None if n == 3 else 2.0) for n in range(24)]
    off_grid = lakehouse.train_row(53, 3.0) | {"hour_local": "2021-09-03 05:30:00"}
    day_2 = [off_grid if n == 5 else lakehouse.train_row(48 + n, 3.0) for n in range(24)]
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        lakehouse.insert(spark, names.table(TRAIN.silver), [*day_0, *day_1, *day_2])
        assert build_profile(spark, names, training_end=_day(0), version=1) == 1
        stamp = datetime(2026, 12, 6, tzinfo=UTC)
        write_completeness(spark, names, as_of=_day(3), reconciled_at=stamp)
        states = _states(spark, names)
    found = [states[_day(n)][:3] for n in range(3)]
    hours = [local_day_hours(_day(n)) for n in range(3)]
    assert found == [
        (hours[0], hours[0], COMPLETE),
        (hours[1], hours[1] - 1, PROVISIONAL),
        (hours[2], hours[2] - 1, PROVISIONAL),
    ], found
