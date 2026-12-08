# tests/test_batch_manifest.py
"""Check ops_batch_manifest in local Spark: the table the module creates, what a new id gets,
that the first manifest of an id stands, and what a failed history read leaves (INT-004).

The target, quarantine, column and source names are written out here, not taken from the
module, so that a module that writes only to a different target is detected.

TWO SOURCES FOR THE REAL HISTORY SWEEPS. For this module the registry the writer reads is
cut to two of its sources (the fixture two_sources), so a call that completes both sweeps
makes ten history lookups of five tables, and a manifest produced from those sweeps has two
rows. This is intended to keep the time these tests add to the Spark gate small. One Spark
test sets manifest.SOURCES back to the full registry and writes seven rows, with the
snapshot supplied by the test. The seven-source roster, which lookup value each version
field receives, and the empty, matching, version-mismatch and listed malformed cases of
stored rows are checked in test_manifest_task.py.

The four bronze and silver names are constructed from the two source names. The five input
tables are one-column Delta tables with no row: the module reads their histories, and the
tests move their versions with table-property updates. The first seven Spark tests share one
schema; the fixture `first` makes the first two calls of the writer, and the third test
advances the shared input tables.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, fields
from itertools import count

import lakehouse
import pytest
from delta.tables import DeltaTable
from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession
from pyspark.sql import functions as fn

from nonvacuous import nonempty
from prosumers_pipeline.bronze import manifest
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import SOURCES

# One physical row of the manifest as a test reads it: source, bronze, silver, quarantine.
type Stored = tuple[str, int, int, int]
# One entry of the manifest table's history: version, operation, and the reported
# numTargetRowsInserted metric when present.
type Entry = tuple[int, str, str | None]

TABLE = "ops_batch_manifest"
QUARANTINE = "silver_quarantine"
TWO = ("train", "client")
INPUTS = (QUARANTINE, *(f"{layer}_{name}" for name in TWO for layer in ("bronze", "silver")))
SIX = (
    "manifest_id STRING NOT NULL, source STRING NOT NULL, bronze_version BIGINT NOT NULL, "
    "silver_version BIGINT NOT NULL, quarantine_version BIGINT NOT NULL, "
    "recorded_at TIMESTAMP NOT NULL"
)
_IDS = count(1)
_UPDATES = count(1)

# These tests use a local Spark session and write Delta tables. The default run leaves them
# out. Run them with uv run pytest -m spark.
pytestmark = pytest.mark.spark


@dataclass(frozen=True)
class First:
    """The first manifest of the schema, and what was read around its two calls."""

    manifest_id: str
    expected: list[Stored]
    written: list[manifest.SourceVersions]
    history: list[Entry]
    again: list[manifest.SourceVersions]
    history_after_again: list[Entry]
    physical_after_again: list[Stored]


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session these tests use."""
    return lakehouse.session()


@pytest.fixture(scope="module")
def two_sources() -> Iterator[None]:
    """While this fixture is active, manifest.SOURCES holds the two source entries whose names
    are in TWO, except during the seven-record test."""
    patch = pytest.MonkeyPatch()
    kept = tuple(source for source in SOURCES if source.name in TWO)
    assert sorted(source.name for source in kept) == sorted(TWO)
    patch.setattr(manifest, "SOURCES", kept)
    yield
    patch.undo()


@pytest.fixture(scope="module")
def names(spark: SparkSession, two_sources: None) -> Iterator[Names]:
    """One schema for this module: four source tables and the quarantine. The manifest table
    is not created here: the fixture first leaves that to the module."""
    del two_sources
    with lakehouse.schema(spark) as made:
        for table in INPUTS:
            spark.sql(f"CREATE TABLE {made.table(table)} (n INT) USING DELTA")
        # One property update is issued on bronze_train and two on silver_client, so that the
        # records do not all hold the same three versions; the first test asserts that.
        _update(spark, made.table("bronze_train"))
        _update(spark, made.table("silver_client"))
        _update(spark, made.table("silver_client"))
        yield made


@pytest.fixture(scope="module")
def first(spark: SparkSession, names: Names) -> First:
    """Write the first manifest of the schema while ops_batch_manifest does not exist, read
    the table's whole history, call the writer again for the same id, then reread the history
    and sample the physical rows after the retry."""
    assert not spark.catalog.tableExists(names.table(TABLE))
    expected = _expected(spark, names)
    one = _new_id()
    written = manifest.write_manifest(spark, names, one)
    history = _history(spark, names)
    again = manifest.write_manifest(spark, names, one)
    return First(
        one,
        expected,
        written,
        history,
        again,
        _history(spark, names),
        _physical(spark, names, one),
    )


def _new_id() -> str:
    """The next id of this module's counter: no two calls give the same id."""
    return f"batch-{next(_IDS):03d}"


def _update(spark: SparkSession, table: str) -> None:
    """Issue one table-property update."""
    spark.sql(f"ALTER TABLE {table} SET TBLPROPERTIES ('test.update' = '{next(_UPDATES)}')")


def _version(spark: SparkSession, table: str) -> int:
    """The table's latest version, read from its history by the test itself."""
    (row,) = DeltaTable.forName(spark, table).history(1).select("version").collect()
    return int(row["version"])


def _history(spark: SparkSession, names: Names) -> list[Entry]:
    """Every entry of the manifest table's history, oldest first."""
    rows = DeltaTable.forName(spark, names.table(TABLE)).history().collect()
    return sorted(
        (
            int(row["version"]),
            str(row["operation"]),
            (row["operationMetrics"] or {}).get("numTargetRowsInserted"),
        )
        for row in rows
    )


def _expected(spark: SparkSession, names: Names) -> list[Stored]:
    """The version triples sampled for this test, one for each of the two names above."""
    quarantine = _version(spark, names.table(QUARANTINE))
    return sorted(
        (
            name,
            _version(spark, names.table(f"bronze_{name}")),
            _version(spark, names.table(f"silver_{name}")),
            quarantine,
        )
        for name in TWO
    )


def _physical(spark: SparkSession, names: Names, manifest_id: str) -> list[Stored]:
    """The source and three versions of every physical row the table holds for the id. A row
    stored twice is given twice."""
    rows = (
        spark.table(names.table(TABLE))
        .filter(fn.col("manifest_id") == manifest_id)
        .select("source", "bronze_version", "silver_version", "quarantine_version")
        .collect()
    )
    return sorted(
        (
            str(row["source"]),
            int(row["bronze_version"]),
            int(row["silver_version"]),
            int(row["quarantine_version"]),
        )
        for row in rows
    )


def _records(manifest_id: str, rows: list[Stored]) -> list[manifest.SourceVersions]:
    """The expected records for a successful call with these matching rows."""
    return sorted(manifest.SourceVersions(manifest_id, *row) for row in rows)


def _exact_types(records: list[manifest.SourceVersions]) -> None:
    """Every record's five fields are two texts and three integers, by exact type."""
    kinds = (str, str, int, int, int)
    for one in nonempty(records):
        values = [getattr(one, field.name) for field in fields(one)]
        for value, kind in nonempty(list(zip(values, kinds, strict=True))):
            assert type(value) is kind, one


def test_the_module_creates_the_table_and_writes_the_first_manifest_into_it(
    spark: SparkSession, names: Names, first: First
) -> None:
    """The table did not exist. After one call it has the six columns, none of them nullable,
    and the two rows of the id; its whole history then was one creation and one MERGE that
    reported two inserted rows."""
    fields = [
        (field.name, field.dataType.simpleString(), field.nullable)
        for field in spark.table(names.table(TABLE)).schema.fields
    ]
    assert fields == [
        ("manifest_id", "string", False),
        ("source", "string", False),
        ("bronze_version", "bigint", False),
        ("silver_version", "bigint", False),
        ("quarantine_version", "bigint", False),
        ("recorded_at", "timestamp", False),
    ]
    assert first.history == [(0, "CREATE TABLE", None), (1, "MERGE", "2")]
    assert [row[0] for row in first.expected] == sorted(TWO)
    assert len({row[1:] for row in first.expected}) > 1, first.expected
    assert first.written == _records(first.manifest_id, first.expected)
    _exact_types(first.written)


def test_a_second_call_for_the_id_returns_the_same_records_and_commits_nothing(
    first: First,
) -> None:
    """Called again with nothing moved, the same records come back, ids included, the table's
    history is what it was and the id holds its two rows."""
    assert first.again == first.written
    _exact_types(first.again)
    assert first.history_after_again == first.history
    assert first.physical_after_again == first.expected


def test_the_first_manifest_of_an_id_stands_when_one_table_has_moved(
    spark: SparkSession, names: Names, first: First
) -> None:
    """Three times: an id whose stored rows equal the current heads, then one property update
    on one table (the quarantine, a bronze table, a silver table), then a call for that id.
    Each call is refused, the rows of the id stand and the table gets no commit. Each of the
    two ids written after an update records the versions sampled after it, by one MERGE that
    reported two inserted rows."""
    target = names.table(TABLE)
    current, held = first.manifest_id, first.expected
    assert _expected(spark, names) == held
    for moved in nonempty((QUARANTINE, "bronze_client", "silver_train")):
        entries = _history(spark, names)
        head = _version(spark, names.table(moved))
        _update(spark, names.table(moved))
        assert _version(spark, names.table(moved)) == head + 1
        with pytest.raises(manifest.ManifestError, match="other versions"):
            manifest.write_manifest(spark, names, current)
        assert _physical(spark, names, current) == held
        assert _history(spark, names) == entries
        if moved == "silver_train":
            break
        current, held = _new_id(), _expected(spark, names)
        before = _version(spark, target)
        assert manifest.write_manifest(spark, names, current) == _records(current, held)
        assert _physical(spark, names, current) == held
        assert _history(spark, names)[before + 1 :] == [(before + 1, "MERGE", "2")]
    assert _physical(spark, names, first.manifest_id) == first.expected


@pytest.mark.usefixtures("first")
def test_an_id_with_a_row_stored_twice_is_refused_and_left_as_it_is(
    spark: SparkSession, names: Names
) -> None:
    """One row of an id is inserted a second time by the test: a call for the id is refused,
    the three rows stay and the table gets no commit."""
    target = names.table(TABLE)
    one = _new_id()
    manifest.write_manifest(spark, names, one)
    stored = spark.table(target).filter(fn.col("manifest_id") == one)
    stored.filter(fn.col("source") == "client").write.insertInto(target)
    twice = _physical(spark, names, one)
    assert len(twice) == len(TWO) + 1, twice
    entries = _history(spark, names)
    with pytest.raises(manifest.ManifestError, match="not one per source"):
        manifest.write_manifest(spark, names, one)
    assert _physical(spark, names, one) == twice
    assert _history(spark, names) == entries


@pytest.mark.usefixtures("first")
def test_the_merge_inserts_only_the_rows_whose_id_and_source_hold_none(
    spark: SparkSession, names: Names
) -> None:
    """insert_new itself, on an id that already holds one of its two keys with other
    versions, while at least one other id holds both sources: the held row is the same in
    all six fields before and after, and the MERGE reports one inserted row."""
    target = names.table(TABLE)
    one = _new_id()
    wanted = [
        manifest.SourceVersions(one, name, 500 + n, 600 + n, 700) for n, name in enumerate(TWO)
    ]
    manifest.insert_new(spark, names, [manifest.SourceVersions(one, "client", 1, 2, 3)])
    held_row = (fn.col("manifest_id") == one) & (fn.col("source") == "client")
    (held,) = spark.table(target).filter(held_row).collect()
    assert len(held) == 6, held
    before = _version(spark, target)
    manifest.insert_new(spark, names, wanted)
    assert _history(spark, names)[before + 1 :] == [(before + 1, "MERGE", "1")]
    assert spark.table(target).filter(held_row).collect() == [held]
    others = [(name, 500 + n, 600 + n, 700) for n, name in enumerate(TWO) if name != "client"]
    assert _physical(spark, names, one) == sorted([("client", 1, 2, 3), *others])


@pytest.mark.usefixtures("first")
def test_seven_records_go_through_the_writer_and_the_target_by_one_merge(
    spark: SparkSession, names: Names, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The test sets manifest.SOURCES back to the full registry and compares the sorted names
    written out here with the sorted names of the restored registry entries. It replaces
    one_snapshot, the function that reads the registry and the histories, with a stub that
    returns seven records, one for each of those names, in descending source-name order. The
    rest of the writer and the Delta target are real. The call returns the seven records with
    exact field types, the target holds their seven rows under the id, and the history
    entries after the target's version before the call are one MERGE that reported seven
    inserted rows."""
    seven = (
        "train",
        "client",
        "electricity_prices",
        "gas_prices",
        "forecast_weather",
        "historical_weather",
        "weather_station_to_county_mapping",
    )
    monkeypatch.setattr(manifest, "SOURCES", SOURCES)
    assert sorted(seven) == sorted(source.name for source in vars(manifest)["SOURCES"])
    one = _new_id()
    rows = sorted((name, 40 + n, 60 + n, 9) for n, name in enumerate(seven))
    supplied = _records(one, rows)
    monkeypatch.setattr(manifest, "one_snapshot", lambda *_: list(reversed(supplied)))
    before = _version(spark, names.table(TABLE))
    returned = manifest.write_manifest(spark, names, one)
    assert returned == supplied
    _exact_types(returned)
    assert _physical(spark, names, one) == rows
    assert _history(spark, names)[before + 1 :] == [(before + 1, "MERGE", "7")]


def test_an_error_at_the_last_history_lookup_leaves_an_existing_id_as_it_is(
    spark: SparkSession, names: Names, first: First, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error is injected at the tenth and last history lookup of a call for the first id,
    after nine real lookups: it reaches the caller, the rows of the id stay and the table
    gets no commit."""
    entries = _history(spark, names)
    real = manifest.latest_version
    calls = count(1)

    def failing(session: SparkSession, table: str) -> int:
        if next(calls) == 2 * len(INPUTS):
            raise RuntimeError("the history could not be read")
        return real(session, table)

    monkeypatch.setattr(manifest, "latest_version", failing)
    with pytest.raises(RuntimeError, match="could not be read"):
        manifest.write_manifest(spark, names, first.manifest_id)
    assert next(calls) == 2 * len(INPUTS) + 1
    assert _physical(spark, names, first.manifest_id) == first.expected
    assert _history(spark, names) == entries


def _missing(caught: pytest.ExceptionInfo[AnalysisException]) -> str | None:
    """The table the exception's tableName parameter names."""
    return (caught.value.getMessageParameters() or {}).get("tableName")


def _tables(spark: SparkSession, names: Names) -> list[str]:
    """The table names in names.schema in the current catalog, sorted. Names that carry a
    catalog are refused: this helper does not address one."""
    assert not names.catalog, names
    return sorted(table.name for table in spark.catalog.listTables(names.schema))


def test_the_table_listing_refuses_names_that_carry_a_catalog(spark: SparkSession) -> None:
    """_tables is refused for names with a catalog."""
    with pytest.raises(AssertionError, match="some_catalog"):
        _tables(spark, Names("some_catalog", "some_schema"))


@pytest.mark.usefixtures("two_sources")
def test_missing_inputs_fail_the_call_and_a_malformed_target_is_reported_as_it_is(
    spark: SparkSession,
) -> None:
    """In one schema, before and after the test creates silver_quarantine, with the schema's
    tables checked each time: the call raises an AnalysisException whose tableName equals an
    expected input name, that input is absent, and the checked target is absent afterwards.
    Then target_columns raises on a Parquet target, with the target as tableName; and on a
    Delta target without recorded_at, target_columns reports five columns and check_target
    refuses that list."""
    with lakehouse.schema(spark) as bare:
        assert _tables(spark, bare) == []
        with pytest.raises(AnalysisException) as caught:
            manifest.write_manifest(spark, bare, _new_id())
        named = _missing(caught)
        assert named in {bare.table(table) for table in INPUTS}
        assert named is not None
        assert not spark.catalog.tableExists(named)
        assert _tables(spark, bare) == []
        spark.sql(f"CREATE TABLE {bare.table(QUARANTINE)} (n INT) USING DELTA")
        assert _tables(spark, bare) == [QUARANTINE]
        with pytest.raises(AnalysisException) as caught:
            manifest.write_manifest(spark, bare, _new_id())
        named = _missing(caught)
        assert named in {bare.table(table) for table in INPUTS if table != QUARANTINE}
        assert named is not None
        assert not spark.catalog.tableExists(named)
        assert _tables(spark, bare) == [QUARANTINE]
        spark.sql(f"CREATE TABLE {bare.table(TABLE)} ({SIX}) USING PARQUET")
        with pytest.raises(AnalysisException) as caught:
            manifest.target_columns(spark, bare)
        assert _missing(caught) == bare.table(TABLE)
        spark.sql(f"DROP TABLE {bare.table(TABLE)}")
        five = SIX.rsplit(",", 1)[0]
        spark.sql(f"CREATE TABLE {bare.table(TABLE)} ({five}) USING DELTA")
        columns = manifest.target_columns(spark, bare)
        assert columns == [
            ("manifest_id", "string"),
            ("source", "string"),
            ("bronze_version", "bigint"),
            ("silver_version", "bigint"),
            ("quarantine_version", "bigint"),
        ]
        with pytest.raises(manifest.ManifestError, match="not the six of a manifest"):
            manifest.check_target(columns)
