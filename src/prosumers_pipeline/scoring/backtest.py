# src/prosumers_pipeline/scoring/backtest.py
"""F.295: the forecast backtest the score task runs after its live write (contracts/backtest.toml).

The single live forecast is for the day after the data ends, whose actuals never arrive, so the
report holds no MATCHED row and the forecast-error chart draws nothing. The backtest forecasts
earlier days the way the live forecast was made: origins are taken backward from the Champion's
split.test_end, each inside its out-of-sample test window (after split.validation_end), at most
ORIGINS of them; each is scored by the same Champion from features assemble reads as of the
origin's own cutoff block (ML-002); each carries a backtest- batch, so its lineage is told apart
from a live forecast's, and goes through write_forecasts, whose insert-only MERGE never overwrites
a key already held (ML-007). An origin whose batch predictions already holds is skipped, so a
rerun writes nothing new.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Protocol

from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.features.as_of import as_of
from prosumers_pipeline.features.assemble import assemble, forecast_block
from prosumers_pipeline.gold.tables import PREDICTIONS
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring.score import Champion, forecasts, write_forecasts
from prosumers_pipeline.sources import BLOCK, TRAIN

# The declaration contracts/backtest.toml makes (F.294); a proof holds them equal.
ORIGINS = 14
BATCH_PREFIX = "backtest-"
# The split tags training.log_run sets on every run it logs (ML-003).
VALIDATION_END = "split.validation_end"
TEST_END = "split.test_end"
# target_lag_2d reaches a target hour 48 hours after the newest hour its block knows.
LAG = timedelta(hours=48)
_LAST = "_last_hour"


class BacktestWindowError(ValueError):
    """The Champion's run holds no readable test window, so no backtest origin is known."""


class _RunData(Protocol):
    @property
    def tags(self) -> dict[str, str]: ...


class _Run(Protocol):
    @property
    def data(self) -> _RunData: ...


class RunReader(Protocol):
    """The part of mlflow.MlflowClient that reads the Champion's training run back."""

    def get_run(self, run_id: str) -> _Run: ...


def window(reader: RunReader, run_id: str) -> tuple[date, date]:
    """The Champion's out-of-sample test window: after validation_end, up to test_end."""
    tags = reader.get_run(run_id).data.tags
    missing = [name for name in (VALIDATION_END, TEST_END) if name not in tags]
    if missing:
        raise BacktestWindowError(f"run {run_id} lacks {missing}, so no backtest window is known")
    start, end = date.fromisoformat(tags[VALIDATION_END]), date.fromisoformat(tags[TEST_END])
    if not start < end:
        raise BacktestWindowError(f"run {run_id} ends its test window {end} by {start}")
    return start, end


def target_days(spark: SparkSession, names: Names) -> dict[int, date]:
    """Each bronze train block's target day: the day target_lag_2d reaches at that cutoff."""
    train = as_of(spark, names.table(TRAIN.bronze), TRAIN, forecast_block(spark, names))
    rows = train.groupBy(BLOCK).agg(fn.max("hour_local").alias(_LAST)).collect()
    days: dict[int, date] = {}
    known: datetime | None = None
    for row in sorted(rows, key=lambda one: int(one[BLOCK])):
        last: datetime = row[_LAST]
        known = last if known is None else max(known, last)
        days[int(row[BLOCK])] = (known + LAG).date()
    return days


def choose(days: Mapping[int, date], start: date, end: date) -> list[int]:
    """The first block of each target day inside the window, the newest ORIGINS, in block order."""
    first: dict[date, int] = {}
    for block, day in sorted(days.items()):
        if start < day <= end and day not in first:
            first[day] = block
    newest = sorted(first, reverse=True)[:ORIGINS]
    return sorted(first[day] for day in newest)


def held(spark: SparkSession, names: Names) -> set[str]:
    """The backtest batches predictions already holds."""
    table = names.table(PREDICTIONS)
    if not spark.catalog.tableExists(table):
        return set()
    labelled = spark.table(table).where(fn.col("batch_id").startswith(BATCH_PREFIX))
    return {str(row["batch_id"]) for row in labelled.select("batch_id").distinct().collect()}


def backtest(
    spark: SparkSession,
    names: Names,
    champion: Champion,
    reader: RunReader,
    accepted_at: datetime,
) -> list[int]:
    """Forecast each declared origin not yet held, labelled, once per key; return the blocks."""
    start, end = window(reader, champion.run_id)
    done = held(spark, names)
    written: list[int] = []
    for block in choose(target_days(spark, names), start, end):
        batch = f"{BATCH_PREFIX}{block}"
        if batch in done:
            continue
        rows = assemble(spark, names, cutoff=block, batch_id=batch)
        scored = forecasts(
            rows,
            champion,
            batch_id=batch,
            origin_manifest_id=f"backtest:{champion.run_id}",
            accepted_at=accepted_at,
        )
        write_forecasts(spark, names, scored)
        written.append(block)
    return written
