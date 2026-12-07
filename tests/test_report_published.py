# tests/test_report_published.py
"""Check report_staging, verify and publish (B.12).

The report is the fact FULL OUTER JOIN predictions. verify must stop a staged table that is
not that join, and publish must not write a table created under another contract version.

Whether the row filter and the grants survive the INSERT OVERWRITE can only be shown where
row filters exist, in Unity Catalog; no test here claims it.
"""

from __future__ import annotations

from datetime import date

import lakehouse
import pytest
from delta.tables import DeltaTable
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold import report
from prosumers_pipeline.gold.fact import merge_fact
from prosumers_pipeline.gold.report import (
    MATCHED,
    NO_FORECAST,
    PENDING_ACTUAL,
    ContractVersionError,
    HeldError,
    ProbeError,
    VerifyError,
    post_publish_probe,
    publish,
    revoke_sql,
    stage_report,
    verify_staging,
)
from prosumers_pipeline.gold.tables import (
    CONTRACT_PROPERTY,
    DIM_DATE,
    GOLD_CONTRACT,
    PREDICTIONS,
    REPORT_PUBLISHED,
    REPORT_STAGING,
    GoldContractError,
    create_gold,
)
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

# The forecast day: the day after the last day of made-up actuals.
FORECAST_HOUR = 24 + 5
# Two stand-in reader groups: the incident path revokes from whichever groups the run names.
READERS = ("harju_readers", "other_counties_readers")


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _forecast(n: int, value: float) -> dict[str, object]:
    """One made-up prediction for the household consumption segment at the n-th hour."""
    return {
        "county": 0,
        "is_business": False,
        "product_type": 1,
        "is_consumption": True,
        "datetime": lakehouse.hour(n),
        "forecast_kwh": value,
        "model_version": "v1",
        "origin_manifest_id": "scored",
        "batch_id": "b1",
        "run_id": "r1",
        "accepted_at": "2024-01-01 00:00:00",
    }


def _staged(spark: SparkSession, names: Names) -> Names:
    """A lakehouse with a fact, predictions and a staged report that verify accepts.

    The fact holds hours 0 (energy 100), 1 (no energy) and 2 (energy 7). The predictions
    hold hour 1, hour 2 and one hour of the next day, which has no actual yet.
    """
    lakehouse.prepare_gold(spark, names)
    rows = [
        lakehouse.train_row(0, 100.0),
        lakehouse.train_row(1, None),
        lakehouse.train_row(2, 7.0),
    ]
    lakehouse.insert(spark, names.table(TRAIN.silver), rows)
    merge_fact(spark, names, "m1")
    lakehouse.insert(
        spark,
        names.table(PREDICTIONS),
        [_forecast(1, 90.0), _forecast(2, 9.5), _forecast(FORECAST_HOUR, 95.0)],
    )
    stage_report(spark, names)
    return names


def test_the_staged_report_is_the_fact_joined_to_the_predictions(spark: SparkSession) -> None:
    """Check each status, the error, the day offset, and that verify accepts the stage."""
    with lakehouse.schema(spark) as names:
        _staged(spark, names)
        verify_staging(spark, names, binding=False)
        rows = nonempty(spark.table(names.table(REPORT_STAGING)).orderBy("hour_local").collect())
        found = [
            (
                row["row_status"],
                row["actual_kwh"],
                row["forecast_kwh"],
                row["error_kwh"],
                row["day_offset"],
            )
            for row in rows
        ]
        # as_of_date is the day before the last forecast date, which is day 0 here.
        assert found == [
            (NO_FORECAST, 100.0, None, None, 0),
            (MATCHED, None, 90.0, None, 0),
            (MATCHED, 7.0, 9.5, 2.5, 0),
            (PENDING_ACTUAL, None, 95.0, None, 1),
        ], found
        assert {row["county_name"] for row in rows} == {"HARJUMAA"}, rows
        assert len({row["publication_id"] for row in rows}) == 1, rows
        assert {str(row["as_of_date"]) for row in rows} == {lakehouse.day(0)}, rows
        publish(spark, names)
        assert spark.table(names.table(REPORT_PUBLISHED)).count() == len(rows)


def test_verify_stops_a_stage_that_is_not_the_join(spark: SparkSession) -> None:
    """Check each way a stage can differ: changed, moved, lost, added, doubled, off total."""
    with lakehouse.schema(spark) as names:
        _staged(spark, names)
        staging = DeltaTable.forName(spark, names.table(REPORT_STAGING))
        intact = spark.table(names.table(REPORT_STAGING)).collect()

        def restore() -> None:
            lakehouse.replace_rows(
                spark, names.table(REPORT_STAGING), [row.asDict() for row in nonempty(intact)]
            )
            verify_staging(spark, names, binding=False)

        # A forecast changed on a key that exists: totals and counts stay, the rows differ.
        staging.update(
            condition=f"row_status = '{MATCHED}' AND actual_kwh = 7.0", set={"forecast_kwh": "99.0"}
        )
        with pytest.raises(VerifyError, match="are not in the fact joined to the predictions"):
            verify_staging(spark, names, binding=False)
        restore()
        # A forecast-only row moved to another segment: the status counts stay the same.
        staging.update(condition=f"row_status = '{PENDING_ACTUAL}'", set={"product_type": "3"})
        with pytest.raises(VerifyError, match="are not in the fact joined to the predictions"):
            verify_staging(spark, names, binding=False)
        restore()
        # A forecast-only row lost from the stage: only the join holds it. Its actual is
        # NULL, so the grain, the energy total and the dimensions all still pass.
        staging.delete(f"row_status = '{PENDING_ACTUAL}'")
        with pytest.raises(VerifyError, match=r"^0 staged rows .* and 1 rows of that join"):
            verify_staging(spark, names, binding=False)
        restore()
        # A row the join does not give, on a key nobody else has: only the stage holds it.
        pending = next(row for row in intact if row["row_status"] == PENDING_ACTUAL).asDict()
        lakehouse.insert(spark, names.table(REPORT_STAGING), [pending | {"product_type": 3}])
        with pytest.raises(VerifyError, match=r"^1 staged rows .* and 0 rows of that join"):
            verify_staging(spark, names, binding=False)
        restore()
        # The same row staged twice breaks the grain.
        lakehouse.insert(spark, names.table(REPORT_STAGING), [intact[0].asDict()])
        with pytest.raises(VerifyError, match="more than once"):
            verify_staging(spark, names, binding=False)
        restore()
        # An actual changed in the stage: the staged energy no longer sums to the fact's.
        staging.update(condition="actual_kwh = 100.0", set={"actual_kwh": "101.0"})
        with pytest.raises(VerifyError, match="does not sum to the fact"):
            verify_staging(spark, names, binding=False)
        restore()
        # dim_date without the forecast day: the forecast-only row has no date to join.
        DeltaTable.forName(spark, names.table(DIM_DATE)).delete(
            f"local_date = DATE'{lakehouse.day(1)}'"
        )
        with pytest.raises(VerifyError, match="local_date"):
            verify_staging(spark, names, binding=False)


def test_a_mismatched_contract_version_is_rejected_before_any_commit(spark: SparkSession) -> None:
    """Check that publish writes nothing to a table created under another contract version."""
    with lakehouse.schema(spark) as names:
        _staged(spark, names)
        published = names.table(REPORT_PUBLISHED)
        publish(spark, names)
        spark.sql(
            f"ALTER TABLE {published} SET TBLPROPERTIES ('{CONTRACT_PROPERTY}' = 'gold-shapes/v2')"
        )
        commits = DeltaTable.forName(spark, published).history().count()
        rows = nonempty(spark.table(published).collect())
        assert GOLD_CONTRACT != "gold-shapes/v2"
        with pytest.raises(ContractVersionError, match="gold-shapes/v2"):
            publish(spark, names)
        assert DeltaTable.forName(spark, published).history().count() == commits
        assert spark.table(published).collect() == list(rows)


def test_a_failed_probe_holds_the_batch_and_revokes_select(spark: SparkSession) -> None:
    """Check that a published table the probe finds changed loses SELECT and is held.

    The probe passes on the table publish committed. A row lost after the commit fails it: each
    reader's SELECT is revoked, the table is marked held, and the next publish writes nothing.
    """
    with lakehouse.schema(spark) as names:
        _staged(spark, names)
        published = names.table(REPORT_PUBLISHED)
        publish(spark, names, readers=READERS, issue=lambda statement: pytest.fail(statement))
        post_publish_probe(
            spark, names, readers=READERS, issue=lambda statement: pytest.fail(statement)
        )
        DeltaTable.forName(spark, published).delete(f"row_status = '{PENDING_ACTUAL}'")
        issued: list[str] = []
        with pytest.raises(ProbeError, match="1 staged rows are not published"):
            post_publish_probe(spark, names, readers=READERS, issue=issued.append)
        assert issued == list(revoke_sql(names, READERS)), issued
        assert all(
            one.startswith("REVOKE SELECT ON TABLE ") and f" {published} FROM " in one
            for one in nonempty(issued)
        ), issued
        commits = DeltaTable.forName(spark, published).history().count()
        rows = nonempty(spark.table(published).collect())
        with pytest.raises(HeldError, match="held after the failed probe"):
            publish(spark, names, readers=READERS, issue=issued.append)
        assert DeltaTable.forName(spark, published).history().count() == commits
        assert spark.table(published).collect() == list(rows)


def test_publish_probes_the_table_it_committed(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that publish itself runs the probe on its commit and takes the incident path."""
    with lakehouse.schema(spark) as names:
        _staged(spark, names)
        monkeypatch.setattr(report, "probe_published", lambda _spark, _names: ["forced failure"])
        issued: list[str] = []
        with pytest.raises(ProbeError, match="forced failure"):
            publish(spark, names, readers=READERS, issue=issued.append)
        assert issued == list(revoke_sql(names, READERS)), issued


def test_the_date_dimension_reaches_the_last_forecast_date(spark: SparkSession) -> None:
    """Check the dates the report needs, with the flags of predictions written as 0 and 1.

    The date dimension is written again when the report is staged, so the forecast's date is
    in it and verify passes. A predictions table that keeps its two flags as INT is read as
    if they were BOOLEAN.
    """
    with lakehouse.schema(spark) as names:
        spark.sql(
            f"CREATE TABLE {names.table(PREDICTIONS)} (county INT, is_business INT, "
            "product_type INT, is_consumption INT, datetime TIMESTAMP_NTZ, forecast_kwh DOUBLE, "
            "model_version STRING, origin_manifest_id STRING) USING DELTA"
        )
        lakehouse.prepare_gold(spark, names)
        lakehouse.insert(spark, names.table(TRAIN.silver), [lakehouse.train_row(0, 100.0)])
        merge_fact(spark, names, "m1")
        two_days_on = _forecast(48, 5.0) | {"is_business": 0, "is_consumption": 1}
        lakehouse.insert(spark, names.table(PREDICTIONS), [two_days_on])
        stage_report(spark, names)
        verify_staging(spark, names, binding=False)
        dates = sorted(str(row[0]) for row in spark.table(names.table(DIM_DATE)).collect())
        assert dates == [lakehouse.day(0), lakehouse.day(1), lakehouse.day(2)], dates
        staged = nonempty(spark.table(names.table(REPORT_STAGING)).orderBy("hour_local").collect())
        assert [(row["row_status"], row["day_offset"]) for row in staged] == [
            (NO_FORECAST, -1),
            (PENDING_ACTUAL, 1),
        ], staged

        # A forecast for the day before the fact's first date, and a forecast day the caller
        # names: the dimension starts a day earlier and reaches the day after as_of.
        day_before = _forecast(-24, 4.0) | {"is_business": 0, "is_consumption": 1}
        lakehouse.insert(spark, names.table(PREDICTIONS), [day_before])
        as_of = date(2021, 9, 5)
        stage_report(spark, names, as_of)
        verify_staging(spark, names, as_of, binding=False)
        dates = sorted(str(row[0]) for row in spark.table(names.table(DIM_DATE)).collect())
        assert (dates[0], dates[-1], len(dates)) == (lakehouse.day(-1), lakehouse.day(5), 7), dates
        staged = nonempty(spark.table(names.table(REPORT_STAGING)).collect())
        assert {str(row["as_of_date"]) for row in staged} == {lakehouse.day(4)}, staged


def test_a_report_table_without_its_contract_record_is_not_adopted(spark: SparkSession) -> None:
    """Check that the contract version is recorded only by the step that creates the table."""
    with lakehouse.schema(spark) as names:
        spark.sql(f"CREATE TABLE {names.table(REPORT_PUBLISHED)} (county INT) USING DELTA")
        with pytest.raises(GoldContractError, match="without the property"):
            create_gold(spark, names, keys=False)
    with lakehouse.schema(spark) as names:
        create_gold(spark, names, keys=False)
        create_gold(spark, names, keys=False)
        rows = spark.sql(f"SHOW TBLPROPERTIES {names.table(REPORT_PUBLISHED)}").collect()
        assert {row["key"]: row["value"] for row in nonempty(rows)}[
            CONTRACT_PROPERTY
        ] == GOLD_CONTRACT
