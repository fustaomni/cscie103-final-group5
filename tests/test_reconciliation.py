# tests/test_reconciliation.py
"""Check the reduced reconcile task: the probe's record against report_published.

On success, the task compares the probe's publication, county and count triples with a
fresh report count and writes one result row. No test here shows totals across layers or a
completed run: the task records neither.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import lakehouse
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.gold.fact import merge_fact
from prosumers_pipeline.gold.report import publish, stage_report
from prosumers_pipeline.gold.tables import PREDICTIONS, REPORT_PUBLISHED
from prosumers_pipeline.quality import reconcile
from prosumers_pipeline.quality.probe import record_probe
from prosumers_pipeline.quality.reconcile import ReconcileError, record_reconciliation
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

# The file is marked spark. Select it with pytest -m spark.
pytestmark = pytest.mark.spark

# The two table names and the probe's state expected by these tests, written out and not
# imported.
PROBED_TABLE = "ops_probe_results"
RECONCILED_TABLE = "ops_reconciliation"
STATE = "SECURITY_INCOMPLETE"

PROBED = datetime(2026, 12, 7, 20, tzinfo=UTC)
FIRST = datetime(2026, 12, 7, 21, tzinfo=UTC)
SECOND = datetime(2026, 12, 7, 22, tzinfo=UTC)
THIRD = datetime(2026, 12, 7, 23, tzinfo=UTC)


def _forecast(n: int) -> dict[str, object]:
    """One made-up prediction for county 1's household consumption segment at the n-th hour."""
    return {
        "county": 1,
        "is_business": False,
        "product_type": 1,
        "is_consumption": True,
        "datetime": lakehouse.hour(n),
        "forecast_kwh": 9.0,
        "model_version": "v1",
        "origin_manifest_id": "scored",
        "batch_id": "b1",
        "run_id": "r1",
        "accepted_at": "2024-01-01 00:00:00",
    }


# County 0 has five hours. County 1 has two hours, and in its first hour a second row, of
# another product type, whose actual is missing.
FACTS = [
    *(lakehouse.train_row(n, 1.0, county=0) for n in range(5)),
    *(lakehouse.train_row(n, 1.0, county=1) for n in range(2)),
    lakehouse.train_row(0, None, county=1, product_type=2),
]
# County 1 has two forecasts: one whose key is also the key of a silver train row (its
# second hour) and one whose key is not (an hour of the next day). The first test checks
# that county 1 then has four published rows, two of them with an actual.
FORECASTS = [_forecast(1), _forecast(24 + 5)]


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _publish(spark: SparkSession, names: Names) -> str:
    """Make silver train and the predictions hold the made-up rows, then merge, stage and
    publish. Gives the publication id report_published then holds."""
    lakehouse.replace_rows(spark, names.table(TRAIN.silver), FACTS)
    lakehouse.replace_rows(spark, names.table(PREDICTIONS), FORECASTS)
    merge_fact(spark, names, "m1")
    stage_report(spark, names)
    publish(spark, names, readers=(), issue=pytest.fail)
    ids = spark.table(names.table(REPORT_PUBLISHED)).select("publication_id").distinct().collect()
    assert len(ids) == 1, ids
    return str(ids[0][0])


def _recorded(spark: SparkSession, names: Names) -> list[tuple[str, int, int, str]]:
    """The rows of ops_reconciliation without their time."""
    table = spark.table(names.table(RECONCILED_TABLE))
    return [(row[0], row[1], row[2], row[3]) for row in table.collect()]


def _at(spark: SparkSession, names: Names, when: datetime) -> int:
    """How many rows of ops_reconciliation carry exactly this time."""
    table = spark.table(names.table(RECONCILED_TABLE))
    return table.filter(fn.col("reconciled_at") == fn.lit(when)).count()


def _version(spark: SparkSession, names: Names) -> int:
    """The latest Delta version of ops_reconciliation."""
    history = spark.sql(f"DESCRIBE HISTORY {names.table(RECONCILED_TABLE)}")
    latest = history.agg(fn.max("version")).first()
    assert latest is not None
    return int(latest[0])


def _rewrite_probe(spark: SparkSession, names: Names, column: str, value: object) -> None:
    """Overwrite ops_probe_results with its own rows, the column of county 1 set to a value."""
    table = names.table(PROBED_TABLE)
    held = spark.table(table)
    rows = spark.createDataFrame(held.collect(), held.schema)
    changed = rows.withColumn(
        column, fn.when(fn.col("county") == 1, value).otherwise(fn.col(column))
    )
    changed.select(*held.columns).write.insertInto(table, overwrite=True)


def test_a_probe_record_that_equals_the_report_is_reconciled(spark: SparkSession) -> None:
    """Five rows in county 0 and four in county 1, probed: one row with the publication,
    nine rows, two counties, the probe's state and the time given, in a table of five
    required columns. A second call leaves one row, with the second time."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        publication = _publish(spark, names)
        published = spark.table(names.table(REPORT_PUBLISHED)).filter("county = 1")
        assert published.count() == 4
        assert published.filter("actual_kwh IS NOT NULL").count() == 2
        record_probe(spark, names, probed_at=PROBED)
        assert record_reconciliation(spark, names, reconciled_at=FIRST) == (publication, 9)
        assert _recorded(spark, names) == [(publication, 9, 2, STATE)]
        assert _at(spark, names, FIRST) == 1
        stored = spark.table(names.table(RECONCILED_TABLE)).schema
        assert [
            (field.name, field.dataType.simpleString(), field.nullable) for field in stored
        ] == [
            ("publication_id", "string", False),
            ("published_rows", "bigint", False),
            ("counties", "int", False),
            ("security_state", "string", False),
            ("reconciled_at", "timestamp", False),
        ]
        assert record_reconciliation(spark, names, reconciled_at=SECOND) == (publication, 9)
        assert _recorded(spark, names) == [(publication, 9, 2, STATE)]
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (0, 1)


def test_the_state_written_is_the_one_the_probe_rows_carry(spark: SparkSession) -> None:
    """Every probe row is rewritten to carry another state. The reconciled row carries that
    state, not the one the probe writes."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        publication = _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        table = names.table(PROBED_TABLE)
        held = spark.table(table)
        rows = spark.createDataFrame(held.collect(), held.schema)
        other = rows.withColumn("security_state", fn.lit("ANOTHER_STATE"))
        other.select(*held.columns).write.insertInto(table, overwrite=True)
        assert record_reconciliation(spark, names, reconciled_at=FIRST) == (publication, 9)
        assert _recorded(spark, names) == [(publication, 9, 2, "ANOTHER_STATE")]


def test_the_same_rows_published_again_after_the_probe_are_refused(spark: SparkSession) -> None:
    """After a reconciled first publication, the same fixture inputs are republished under a
    new publication id. Before a fresh probe, reconcile refuses the call, and
    ops_reconciliation keeps its row, its time and its Delta version. After a probe of the
    second publication it is reconciled, with the third time."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        first = _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        record_reconciliation(spark, names, reconciled_at=FIRST)
        version = _version(spark, names)
        second = _publish(spark, names)
        assert second != first
        with pytest.raises(ReconcileError):
            record_reconciliation(spark, names, reconciled_at=SECOND)
        assert _recorded(spark, names) == [(first, 9, 2, STATE)]
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (1, 0)
        assert _version(spark, names) == version
        record_probe(spark, names, probed_at=PROBED)
        assert record_reconciliation(spark, names, reconciled_at=THIRD) == (second, 9)
        assert _recorded(spark, names) == [(second, 9, 2, STATE)]
        assert [_at(spark, names, when) for when in (FIRST, SECOND, THIRD)] == [0, 0, 1]


def test_a_count_that_differs_from_the_probe_record_is_refused(spark: SparkSession) -> None:
    """The probe's row of county 1 is rewritten with one row more than report_published has
    there: same publication, same counties, another count. The call is refused, and
    ops_reconciliation is absent after the refusal."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        _rewrite_probe(spark, names, "published_rows", fn.col("published_rows") + 1)
        probed = spark.table(names.table(PROBED_TABLE)).collect()
        assert sorted((row["county"], row["published_rows"]) for row in probed) == [(0, 5), (1, 5)]
        with pytest.raises(ReconcileError):
            record_reconciliation(spark, names, reconciled_at=FIRST)
        assert not spark.catalog.tableExists(names.table(RECONCILED_TABLE))


def test_two_publications_in_both_tables_are_refused(spark: SparkSession) -> None:
    """In report_published and in ops_probe_results alike, county 1's rows are put under a
    second publication id, so the grouped publication, county and count triples agree and
    no county has two ids. The call is refused, and ops_reconciliation is absent after the
    refusal."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        other = fn.when(fn.col("county") == 1, fn.lit("another-publication"))
        for table in (names.table(REPORT_PUBLISHED), names.table(PROBED_TABLE)):
            held = spark.table(table)
            rows = spark.createDataFrame(held.collect(), held.schema)
            split = rows.withColumn("publication_id", other.otherwise(fn.col("publication_id")))
            split.select(*held.columns).write.insertInto(table, overwrite=True)
        report = spark.table(names.table(REPORT_PUBLISHED))
        counted = report.groupBy("publication_id", "county").count().collect()
        probed = spark.table(names.table(PROBED_TABLE)).collect()
        assert sorted((row[1], row[2]) for row in counted) == [(0, 5), (1, 4)]
        assert sorted((row["county"], row["published_rows"]) for row in probed) == [(0, 5), (1, 4)]
        assert len({row[0] for row in counted}) == 2
        assert {row[0] for row in counted} == {row["publication_id"] for row in probed}
        with pytest.raises(ReconcileError):
            record_reconciliation(spark, names, reconciled_at=FIRST)
        assert not spark.catalog.tableExists(names.table(RECONCILED_TABLE))


def test_an_empty_probe_record_and_two_states_are_refused(spark: SparkSession) -> None:
    """With its two rows under two different security states ops_probe_results is refused.
    Emptied, it is refused as well. ops_reconciliation is absent after the second refusal."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        _rewrite_probe(spark, names, "security_state", fn.lit("ANOTHER_STATE"))
        probed = spark.table(names.table(PROBED_TABLE))
        assert sorted(row[0] for row in probed.select("security_state").collect()) == [
            "ANOTHER_STATE",
            STATE,
        ]
        with pytest.raises(ReconcileError):
            record_reconciliation(spark, names, reconciled_at=FIRST)
        table = names.table(PROBED_TABLE)
        spark.table(table).limit(0).write.insertInto(table, overwrite=True)
        assert spark.table(table).count() == 0
        with pytest.raises(ReconcileError):
            record_reconciliation(spark, names, reconciled_at=FIRST)
        assert not spark.catalog.tableExists(names.table(RECONCILED_TABLE))


def test_the_entry_point_reconciles_with_the_settings_names_and_a_current_time(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """main, with the session and the settings replaced: the row is recorded under the
    settings' names, with a time between the clock reads around the call."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        publication = _publish(spark, names)
        record_probe(spark, names, probed_at=PROBED)
        monkeypatch.setattr(reconcile, "session", lambda: spark)
        monkeypatch.setattr(reconcile, "settings", lambda: SimpleNamespace(names=names))
        earlier = datetime.now(UTC)
        reconcile.main()
        later = datetime.now(UTC)
        assert _recorded(spark, names) == [(publication, 9, 2, STATE)]
        times = spark.table(names.table(RECONCILED_TABLE)).filter(
            fn.col("reconciled_at").between(fn.lit(earlier), fn.lit(later))
        )
        assert times.count() == 1
