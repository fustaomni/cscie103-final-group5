# tests/test_features_stage.py
"""F.156: the features task writes one row per target hour with every declared feature.

Bronze holds one segment's train hours, a client, electricity and gas prices, a weather
forecast and the station map, every measure 1.0 at block 1. The features task writes the
target day the 2-day lag reaches, once per batch. A correction at block 2 holds 2.0
everywhere, and a batch cut at block 1 never sees it (contracts/as-of-features.toml).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from lakehouse import FIRST_HOUR, append_bronze, day, sample, schema, session
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.features.as_of import CALENDAR, SOURCED
from prosumers_pipeline.features.assemble import assemble, forecast_block
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring.features import FEATURES, write_features
from prosumers_pipeline.sources import (
    CLIENT,
    ELECTRICITY_PRICES,
    FORECAST_WEATHER,
    GAS_PRICES,
    TRAIN,
    WEATHER_STATION_TO_COUNTY_MAPPING,
    Source,
)

# Train reaches back 7 days before the first target hour, so both lags are known.
TRAIN_HOURS = range(-120, 48)
# The hours the price and weather files label, around every target hour.
LABELLED_HOURS = range(40, 100)
# The days the gas prices and the client snapshots are dated, around every target day.
DATED_DAYS = range(0, 6)
DECLARED = sorted({*SOURCED, *CALENDAR})


def _append(spark: SparkSession, names: Names, source: Source, rows: list[dict[str, str]]) -> None:
    """Append the rows to the source's bronze table."""
    append_bronze(spark, source, names.table(source.bronze), rows)


def _seed(spark: SparkSession, names: Names, *, block: int, value: float) -> None:
    """Every source the features read, at one block, every measure the one value."""
    seeded = [
        (TRAIN, TRAIN_HOURS),
        (ELECTRICITY_PRICES, LABELLED_HOURS),
        (GAS_PRICES, DATED_DAYS),
        (FORECAST_WEATHER, LABELLED_HOURS),
    ]
    for source, keys in nonempty(seeded):
        rows = [sample(source, n, block=block, value=value) for n in nonempty(list(keys))]
        _append(spark, names, source, rows)
    # County 0's client, one snapshot per dated day: sample dates every client row day 0.
    client = sample(CLIENT, 0, block=block, value=value)
    snapshots = [client | {"date": day(n)} for n in nonempty(list(DATED_DAYS))]
    _append(spark, names, CLIENT, snapshots)


def _seed_stations(spark: SparkSession, names: Names) -> None:
    """The one weather point of the made-up forecast, mapped to county 0."""
    mapping = WEATHER_STATION_TO_COUNTY_MAPPING
    _append(spark, names, mapping, [sample(mapping, 0, value=0.0)])


def _target_hours() -> list[datetime]:
    """The hours of the newest day the 2-day lag of the made-up train hours reaches."""
    shifted = [FIRST_HOUR + timedelta(hours=n + 48) for n in nonempty(list(TRAIN_HOURS))]
    newest = max(one.date() for one in shifted)
    return sorted(one for one in shifted if one.date() == newest)


@pytest.mark.spark
def test_the_features_task_writes_one_row_per_target_hour_with_every_declared_feature() -> None:
    """F.156: the target day's hours, once each, every declared feature known; a rerun adds none."""
    spark = session()
    with schema(spark) as names:
        _seed(spark, names, block=1, value=1.0)
        _seed_stations(spark, names)
        cutoff = forecast_block(spark, names)
        rows = assemble(spark, names, cutoff=cutoff, batch_id="b1")
        write_features(spark, names, rows)
        write_features(spark, names, rows)
        written = list(nonempty(spark.table(names.table(FEATURES)).collect()))
    assert cutoff == 1, cutoff
    assert sorted(row["datetime"] for row in written) == _target_hours(), written
    for row in nonempty(written):
        missing = [name for name in nonempty(DECLARED) if row[name] is None]
        assert missing == [], (row["datetime"], missing)
        assert (row["batch_id"], row["data_block_id"]) == ("b1", 1), row


@pytest.mark.spark
def test_a_value_later_than_the_cutoff_never_reaches_the_features_table() -> None:
    """F.156: block 2 corrects every value to 2.0; the batch cut at block 1 holds only 1.0."""
    spark = session()
    with schema(spark) as names:
        _seed(spark, names, block=1, value=1.0)
        _seed(spark, names, block=2, value=2.0)
        _seed_stations(spark, names)
        write_features(spark, names, assemble(spark, names, cutoff=1, batch_id="b1"))
        written = list(nonempty(spark.table(names.table(FEATURES)).collect()))
    assert len(written) == len(_target_hours()), written
    seen = {row[name] for row in nonempty(written) for name in nonempty(sorted(SOURCED))}
    assert seen == {1.0}, seen
