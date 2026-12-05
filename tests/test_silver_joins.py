# tests/test_silver_joins.py
"""Check the two joins gold reads: train to prices, and train to gas prices (B.5).

Both are LEFT joins that keep the train row when nothing matches. The test builds silver rows
by hand, so it can place a missing price inside the loaded span, outside it, and on the
spring clock-change hour, and can duplicate a key on the price side.
"""

from __future__ import annotations

from datetime import datetime

import lakehouse
import pytest
from pyspark.sql import SparkSession

from prosumers_pipeline.quality import joins
from prosumers_pipeline.quality.joins import JoinCheckError, check_joins
from prosumers_pipeline.sources import ELECTRICITY_PRICES, GAS_PRICES, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

# The hour the Estonian clock skips in spring 2022, counted from the first made-up hour.
SPRING_GAP = int((datetime(2022, 3, 27, 3) - lakehouse.FIRST_HOUR).total_seconds() // 3600)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def test_every_join_keeps_its_declared_row_count_and_unmatched_limit(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check the five checks of each join, the span rule, and each way a join can break."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        train, prices, gas = (
            names.table(one.silver) for one in (TRAIN, ELECTRICITY_PRICES, GAS_PRICES)
        )
        # Train hours 0 to 4 on day 0. Prices cover hours 1 to 3, so hours 0 and 4 lie
        # outside the loaded span. Gas covers day 0.
        lakehouse.insert(spark, train, [lakehouse.train_row(n, 1.0 + n) for n in range(5)])
        lakehouse.insert(spark, prices, [lakehouse.price_row(n, 40.0 + n) for n in (1, 2, 3)])
        lakehouse.insert(spark, gas, [lakehouse.gas_row(0, 30.0)])
        price_report, gas_report = check_joins(spark, names)
        assert (price_report.rule, gas_report.rule) == ("span", "span"), price_report
        assert (price_report.train_rows, price_report.joined_rows) == (5, 5), price_report

        # The exact counts decide when silver train holds the row count of the full load.
        # Here the full load is declared to be these 5 rows, with 2 and 0 unmatched.
        monkeypatch.setattr(joins, "FULL_LOAD_TRAIN_ROWS", 5)
        monkeypatch.setattr(joins, "FULL_LOAD_WITHOUT_PRICE", 2)
        monkeypatch.setattr(joins, "FULL_LOAD_WITHOUT_GAS", 0)
        assert [one.rule for one in check_joins(spark, names)] == ["exact", "exact"]
        monkeypatch.setattr(joins, "FULL_LOAD_WITHOUT_PRICE", 3)
        with pytest.raises(JoinCheckError, match="full load"):
            check_joins(spark, names)
        monkeypatch.undo()
        assert (price_report.unmatched_rows, price_report.unmatched_inside_span) == (2, 0)
        assert price_report.unmatched_outside_span == 2, price_report
        assert (gas_report.joined_rows, gas_report.unmatched_rows) == (5, 0), gas_report

        # A missing price at 03:00 on the spring clock-change date is expected inside the span.
        # Hour 4 gets its price, so the only train hour inside the span without one is the gap.
        lakehouse.insert(spark, train, [lakehouse.train_row(SPRING_GAP, 1.0)])
        lakehouse.insert(
            spark,
            prices,
            [lakehouse.price_row(4, 44.0), lakehouse.price_row(SPRING_GAP + 1, 50.0)],
        )
        lakehouse.insert(spark, gas, [lakehouse.gas_row(SPRING_GAP // 24, 31.0)])
        price_report, gas_report = check_joins(spark, names)
        assert price_report.unmatched_inside_span == 1, price_report
        assert price_report.unmatched_outside_span == 1, price_report
        assert gas_report.unmatched_rows == 0, gas_report

        # Hour 30 lies inside both spans. Without a price the price join fails; with a price
        # and no gas price for its date, the gas join fails; with both, the checks pass.
        lakehouse.insert(spark, train, [lakehouse.train_row(30, 1.0)])
        with pytest.raises(JoinCheckError, match="train to prices"):
            check_joins(spark, names)
        lakehouse.insert(spark, prices, [lakehouse.price_row(30, 45.0)])
        with pytest.raises(JoinCheckError, match="train to gas"):
            check_joins(spark, names)
        lakehouse.insert(spark, gas, [lakehouse.gas_row(1, 30.5)])
        price_report, gas_report = check_joins(spark, names)
        assert (price_report.joined_rows, gas_report.joined_rows) == (7, 7), price_report

        # A key duplicated on the price side would double train rows: the check stops first.
        lakehouse.insert(
            spark, prices, [lakehouse.price_row(2, 99.0) | {"forecast_date": lakehouse.hour(900)}]
        )
        with pytest.raises(JoinCheckError, match="duplicated"):
            check_joins(spark, names)
