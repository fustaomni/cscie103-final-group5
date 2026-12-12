# tests/test_probe_results.py
"""Check the reduced probe task: the county counts of report_published in ops_probe_results.

The task selects no regional probe principal, so no test here shows a reader's access. The
production lookup reads Unity Catalog's information_schema.row_filters; the tests in which
the names carry a catalog replace that lookup, and use the session's own catalog,
spark_catalog, so those names address the same local tables as the names without one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import lakehouse
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from nonvacuous import nonempty
from prosumers_pipeline.gold.fact import merge_fact
from prosumers_pipeline.gold.report import publish, stage_report
from prosumers_pipeline.gold.tables import PREDICTIONS, REPORT_PUBLISHED, REPORT_STAGING
from prosumers_pipeline.quality import probe
from prosumers_pipeline.quality.probe import ProbeRecordError, record_probe
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

# The file is marked spark. Select it with pytest -m spark.
pytestmark = pytest.mark.spark

# The table name and state expected by these tests, written out and not imported.
RESULTS = "ops_probe_results"
STATE = "SECURITY_INCOMPLETE"

FIRST = datetime(2026, 12, 7, 20, tzinfo=UTC)
SECOND = datetime(2026, 12, 7, 21, tzinfo=UTC)
THIRD = datetime(2026, 12, 7, 22, tzinfo=UTC)
FOURTH = datetime(2026, 12, 7, 23, tzinfo=UTC)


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
# County 1 has two forecasts: one for its second hour, which has a fact row, and one for an
# hour of the next day, which has none. The report then has five rows in county 0 and four
# in county 1; county 1's four rows have two actuals and three hours.
FORECASTS = [_forecast(1), _forecast(24 + 5)]
FIVE_AND_FOUR = (FACTS, FORECASTS)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _publish(
    spark: SparkSession,
    names: Names,
    report: tuple[list[dict[str, object]], list[dict[str, object]]],
) -> str:
    """Make silver train and the predictions hold these rows, then merge, stage and publish.
    Gives the publication id report_published then holds."""
    rows, forecasts = report
    lakehouse.replace_rows(spark, names.table(TRAIN.silver), rows)
    predictions = names.table(PREDICTIONS)
    spark.table(predictions).limit(0).write.insertInto(predictions, overwrite=True)
    if forecasts:
        lakehouse.insert(spark, predictions, forecasts)
    merge_fact(spark, names, "m1")
    stage_report(spark, names)
    publish(spark, names, readers=(), issue=pytest.fail)
    ids = spark.table(names.table(REPORT_PUBLISHED)).select("publication_id").distinct().collect()
    assert len(ids) == 1, ids
    return str(ids[0][0])


def _recorded(spark: SparkSession, names: Names) -> list[tuple[str, int, int, str]]:
    """The rows of ops_probe_results without their time, ordered by county."""
    table = spark.table(names.table(RESULTS)).orderBy("county")
    return [(row[0], row[1], row[2], row[3]) for row in table.collect()]


def _at(spark: SparkSession, names: Names, when: datetime) -> int:
    """How many rows of ops_probe_results carry exactly this time."""
    table = spark.table(names.table(RESULTS))
    return table.filter(fn.col("probed_at") == fn.lit(when)).count()


def _version(spark: SparkSession, names: Names) -> int:
    """The latest Delta version of ops_probe_results."""
    history = spark.sql(f"DESCRIBE HISTORY {names.table(RESULTS)}")
    latest = history.agg(fn.max("version")).first()
    assert latest is not None
    return int(latest[0])


def _split(spark: SparkSession, names: Names) -> None:
    """Overwrite report_published with its own rows, county 1's under a second publication
    id: no county has two ids, and the report has two."""
    report = names.table(REPORT_PUBLISHED)
    held = spark.table(report)
    rows = spark.createDataFrame(held.collect(), held.schema)
    other = fn.when(fn.col("county") == 1, fn.lit("another-publication"))
    split = rows.withColumn("publication_id", other.otherwise(fn.col("publication_id")))
    split.select(*held.columns).write.insertInto(report, overwrite=True)
    ids = spark.table(report).groupBy("county").agg(fn.countDistinct("publication_id"))
    assert sorted((row[0], row[1]) for row in ids.collect()) == [(0, 1), (1, 1)]
    assert spark.table(report).select("publication_id").distinct().count() == 2


def _fail(*_: object) -> bool:
    """A filter lookup that must not be asked."""
    pytest.fail("the lookup ran")


def test_the_probe_records_the_county_counts_of_the_published_rows(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Five rows in county 0 and four in county 1 are published, county 1's being two rows
    without a forecast, one with both a fact and a forecast, and one forecast without a fact
    row. With report_staging emptied, the probe records 5 and 4 under the publication id,
    the state and the time given, in a table of five required columns. The names carry no
    catalog and the lookup is not asked; with an empty string for the catalog it is not asked
    either."""
    monkeypatch.setattr(probe, "filter_is_bound", _fail)
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        publication = _publish(spark, names, FIVE_AND_FOUR)
        published = spark.table(names.table(REPORT_PUBLISHED)).filter("county = 1")
        assert sorted(row[0] for row in published.select("row_status").collect()) == [
            "MATCHED",
            "NO_FORECAST",
            "NO_FORECAST",
            "PENDING_ACTUAL",
        ]
        assert published.filter("actual_kwh IS NOT NULL").count() == 2
        assert published.select("hour_local").distinct().count() == 3
        staging = names.table(REPORT_STAGING)
        spark.table(staging).limit(0).write.insertInto(staging, overwrite=True)
        assert spark.table(staging).count() == 0
        expected = [(publication, 0, 5, STATE), (publication, 1, 4, STATE)]
        assert record_probe(spark, names, probed_at=FIRST) == (publication, 2)
        assert _recorded(spark, names) == expected
        assert _at(spark, names, FIRST) == 2
        stored = spark.table(names.table(RESULTS)).schema
        assert [
            (field.name, field.dataType.simpleString(), field.nullable) for field in stored
        ] == [
            ("publication_id", "string", False),
            ("county", "int", False),
            ("published_rows", "bigint", False),
            ("security_state", "string", False),
            ("probed_at", "timestamp", False),
        ]
        blank = Names("", names.schema)
        assert record_probe(spark, blank, probed_at=SECOND) == (publication, 2)
        assert _recorded(spark, names) == expected
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (0, 2)


def test_a_later_probe_overwrites_the_rows_of_the_one_before(spark: SparkSession) -> None:
    """Two probes of one publication leave two rows with the second time. After a second
    publication that has only county 1, a third probe leaves that county's one row, with the
    third time, and returns one county. After a third publication that has both counties
    again, a fourth probe leaves both rows, with the fourth time."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        first = _publish(spark, names, FIVE_AND_FOUR)
        record_probe(spark, names, probed_at=FIRST)
        assert record_probe(spark, names, probed_at=SECOND) == (first, 2)
        assert _recorded(spark, names) == [(first, 0, 5, STATE), (first, 1, 4, STATE)]
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (0, 2)
        only = [lakehouse.train_row(n, 1.0, county=1) for n in range(3)]
        second = _publish(spark, names, (only, []))
        assert second != first
        assert record_probe(spark, names, probed_at=THIRD) == (second, 1)
        assert _recorded(spark, names) == [(second, 1, 3, STATE)]
        assert [_at(spark, names, when) for when in (FIRST, SECOND, THIRD)] == [0, 0, 1]
        third = _publish(spark, names, FIVE_AND_FOUR)
        assert third not in (first, second)
        assert record_probe(spark, names, probed_at=FOURTH) == (third, 2)
        assert _recorded(spark, names) == [(third, 0, 5, STATE), (third, 1, 4, STATE)]
        assert [_at(spark, names, when) for when in (SECOND, THIRD, FOURTH)] == [0, 0, 2]


def test_refused_reports_make_no_table(spark: SparkSession) -> None:
    """Gold is prepared and nothing is published: report_published has no row. The call is
    refused and ops_probe_results does not exist afterwards. Then a report is published and
    county 1's rows are put under a second publication id: that call is refused as well, and
    ops_probe_results still does not exist."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        assert spark.table(names.table(REPORT_PUBLISHED)).count() == 0
        with pytest.raises(ProbeRecordError):
            record_probe(spark, names, probed_at=FIRST)
        assert not spark.catalog.tableExists(names.table(RESULTS))
        _publish(spark, names, FIVE_AND_FOUR)
        _split(spark, names)
        with pytest.raises(ProbeRecordError):
            record_probe(spark, names, probed_at=FIRST)
        assert not spark.catalog.tableExists(names.table(RESULTS))


def test_four_refused_reports_leave_the_recorded_result_at_its_version(
    spark: SparkSession,
) -> None:
    """After one recorded probe, report_published is made to hold, in turn: county 1's rows
    under a second publication id; its rows with no publication id; its rows and a copy of
    them with no publication id; no row. Each call is refused, and ops_probe_results keeps
    its rows, its time and its Delta version."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        publication = _publish(spark, names, FIVE_AND_FOUR)
        record_probe(spark, names, probed_at=FIRST)
        before, version = _recorded(spark, names), _version(spark, names)
        assert before == [(publication, 0, 5, STATE), (publication, 1, 4, STATE)]
        report = names.table(REPORT_PUBLISHED)
        held = spark.table(report)
        rows = spark.createDataFrame(held.collect(), held.schema)
        nameless = rows.withColumn("publication_id", fn.lit(None).cast("string"))
        _split(spark, names)
        with pytest.raises(ProbeRecordError):
            record_probe(spark, names, probed_at=SECOND)
        assert _recorded(spark, names) == before
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (2, 0)
        assert _version(spark, names) == version
        cases = [(nameless, 9, 1), (rows.unionByName(nameless), 18, 2), (rows.limit(0), 0, 0)]
        for frame, count, ids in nonempty(cases):
            frame.select(*held.columns).write.insertInto(report, overwrite=True)
            now = spark.table(report)
            assert (now.count(), now.select("publication_id").distinct().count()) == (count, ids)
            with pytest.raises(ProbeRecordError):
                record_probe(spark, names, probed_at=SECOND)
            assert _recorded(spark, names) == before
            assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (2, 0)
            assert _version(spark, names) == version


def test_names_with_a_catalog_ask_the_lookup_before_anything_is_written(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The names carry the session's catalog and the filter lookup is replaced. Answering
    False refuses the call and leaves no ops_probe_results. Answering True records the two
    rows with the time given. Answering False again refuses, and the rows, their time and
    the table's version stay. After each call the lookup has been asked once more, with the
    session, the names and report_published."""
    asked: list[tuple[SparkSession, Names, str]] = []
    answers = [False, True, False]

    def bound(session: SparkSession, given: Names, table: str) -> bool:
        asked.append((session, given, table))
        return answers[len(asked) - 1]

    monkeypatch.setattr(probe, "filter_is_bound", bound)
    with lakehouse.schema(spark) as local:
        names = Names("spark_catalog", local.schema)
        one = (spark, names, "report_published")
        lakehouse.prepare_gold(spark, local)
        publication = _publish(spark, local, FIVE_AND_FOUR)
        with pytest.raises(ProbeRecordError):
            record_probe(spark, names, probed_at=FIRST)
        assert asked == [one]
        assert asked[0][0] is spark
        assert not spark.catalog.tableExists(names.table(RESULTS))
        assert record_probe(spark, names, probed_at=FIRST) == (publication, 2)
        assert asked == [one, one]
        assert asked[1][0] is spark
        before, version = _recorded(spark, names), _version(spark, names)
        assert before == [(publication, 0, 5, STATE), (publication, 1, 4, STATE)]
        assert _at(spark, names, FIRST) == 2
        with pytest.raises(ProbeRecordError):
            record_probe(spark, names, probed_at=SECOND)
        assert asked == [one, one, one]
        assert asked[2][0] is spark
        assert _recorded(spark, names) == before
        assert (_at(spark, names, FIRST), _at(spark, names, SECOND)) == (2, 0)
        assert _version(spark, names) == version


def test_the_entry_point_records_with_the_settings_names_and_a_current_time(
    spark: SparkSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """main, with the session and the settings replaced. With names that carry no catalog
    the rows are recorded with a time between the clock reads around the call, and the
    lookup, replaced by a failure, is not asked. With names that carry the session's catalog
    the lookup, now answering True, is asked once with those names, and the rows are
    recorded again, in a new version of the table, with a time between the clock reads
    around that call."""
    with lakehouse.schema(spark) as local:
        lakehouse.prepare_gold(spark, local)
        publication = _publish(spark, local, FIVE_AND_FOUR)
        monkeypatch.setattr(probe, "session", lambda: spark)
        monkeypatch.setattr(probe, "settings", lambda: SimpleNamespace(names=local))
        monkeypatch.setattr(probe, "filter_is_bound", _fail)
        earlier = datetime.now(UTC)
        probe.main()
        between = datetime.now(UTC)
        expected = [(publication, 0, 5, STATE), (publication, 1, 4, STATE)]
        assert _recorded(spark, local) == expected
        results = spark.table(local.table(RESULTS))
        first = results.filter(fn.col("probed_at").between(fn.lit(earlier), fn.lit(between)))
        assert first.count() == 2
        names = Names("spark_catalog", local.schema)
        asked: list[tuple[SparkSession, Names, str]] = []

        def bound(session: SparkSession, given: Names, table: str) -> bool:
            asked.append((session, given, table))
            return True

        monkeypatch.setattr(probe, "settings", lambda: SimpleNamespace(names=names))
        monkeypatch.setattr(probe, "filter_is_bound", bound)
        version = _version(spark, names)
        probe.main()
        later = datetime.now(UTC)
        assert _version(spark, names) == version + 1
        assert len(asked) == 1
        assert asked[0][0] is spark
        assert asked[0][1:] == (names, "report_published")
        assert _recorded(spark, names) == expected
        results = spark.table(names.table(RESULTS))
        second = results.filter(fn.col("probed_at").between(fn.lit(between), fn.lit(later)))
        assert second.count() == 2
