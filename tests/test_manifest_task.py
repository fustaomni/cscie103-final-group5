# tests/test_manifest_task.py
"""Check the manifest task without starting a Spark session: which history each version
comes from, the two readings, when stored records stand or are refused, what the writer does
around its MERGE, and what the entry point does with the run id.

The seven source names and the six columns are written out here. The fourteen bronze and
silver names are constructed from the source names.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import astuple, fields, replace
from types import SimpleNamespace
from typing import cast

import pytest
from pyspark.sql import Row, SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.bronze import manifest
from prosumers_pipeline.runtime import Names, settings
from prosumers_pipeline.sources import SOURCES

type Records = list[manifest.SourceVersions]

NAMES = Names(None, "made_up")
# These tests use no Spark session. Calls that need a session are stubbed or never reached.
NO_SPARK = cast("SparkSession", None)
SEVEN = (
    "train",
    "client",
    "electricity_prices",
    "gas_prices",
    "forecast_weather",
    "historical_weather",
    "weather_station_to_county_mapping",
)
FIFTEEN = (
    "silver_quarantine",
    *(f"{layer}_{name}" for name in SEVEN for layer in ("bronze", "silver")),
)
SIX = [
    ("manifest_id", "string"),
    ("source", "string"),
    ("bronze_version", "bigint"),
    ("silver_version", "bigint"),
    ("quarantine_version", "bigint"),
    ("recorded_at", "timestamp"),
]
AFTER_THE_SNAPSHOT = ("create_manifest", "target_columns", "stored_versions", "insert_new")


def _numbered() -> dict[str, int]:
    """A different version number for each of the fifteen tables, by the name NAMES.table
    returns for it."""
    return {NAMES.table(table): 100 + n for n, table in enumerate(FIFTEEN)}


def _records(numbers: dict[str, int], manifest_id: str = "batch-1") -> Records:
    """What the numbers mean for the seven sources, worked out here and not by the module."""
    quarantine = numbers[NAMES.table("silver_quarantine")]
    return sorted(
        manifest.SourceVersions(
            manifest_id,
            name,
            numbers[NAMES.table(f"bronze_{name}")],
            numbers[NAMES.table(f"silver_{name}")],
            quarantine,
        )
        for name in SEVEN
    )


def _lookups(monkeypatch: pytest.MonkeyPatch, answer: Callable[[int, str], int]) -> list[str]:
    """Replace latest_version: each call is recorded, and `answer` gets the number of the
    call (from 1) and the table. Give the list the calls are recorded in."""
    calls: list[str] = []

    def look_up(_: SparkSession, table: str) -> int:
        calls.append(table)
        return answer(len(calls), table)

    monkeypatch.setattr(manifest, "latest_version", look_up)
    return calls


def _recorders(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the four target-access functions write_manifest calls after the snapshot by
    recorders. Give the list their names are recorded in."""
    called: list[str] = []
    for name in AFTER_THE_SNAPSHOT:
        monkeypatch.setattr(manifest, name, lambda *_, _name=name: called.append(_name))
    return called


def test_the_registry_holds_the_seven_sources_written_out_here() -> None:
    """The names in SEVEN are the registry's, each once, in any order."""
    assert sorted(source.name for source in SOURCES) == sorted(SEVEN)
    assert len(SOURCES) == len(set(SEVEN)) == len(SEVEN)
    assert len(set(FIFTEEN)) == 2 * len(SEVEN) + 1


def test_each_version_comes_from_the_history_of_its_own_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fifteen names, fifteen different numbers: each version field receives the simulated
    lookup value for its expected table."""
    numbers = _numbered()
    assert len(set(numbers.values())) == len(FIFTEEN), numbers
    _lookups(monkeypatch, lambda _, table: numbers[table])
    read = manifest.read_versions(NO_SPARK, NAMES, "batch-1")
    assert sorted(read) == _records(numbers)


@pytest.mark.parametrize("table", FIFTEEN)
def test_a_table_that_moves_between_the_two_readings_is_refused(
    monkeypatch: pytest.MonkeyPatch, table: str
) -> None:
    """A simulated advance of one of the fifteen tables between the two readings."""
    numbers = _numbered()
    moved = NAMES.table(table)
    assert moved in numbers

    def answer(call: int, name: str) -> int:
        return numbers[name] + (1 if call > len(numbers) and name == moved else 0)

    calls = _lookups(monkeypatch, answer)
    with pytest.raises(manifest.ManifestError, match="moved"):
        manifest.one_snapshot(NO_SPARK, NAMES, "batch-1")
    assert sorted(calls) == sorted([*numbers, *numbers])


def test_two_readings_that_agree_give_the_versions_looked_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing moved: the result equals the fixed lookup values, after two complete passes
    over the fifteen tables."""
    numbers = _numbered()
    calls = _lookups(monkeypatch, lambda _, table: numbers[table])
    snapshot = manifest.one_snapshot(NO_SPARK, NAMES, "batch-1")
    assert sorted(snapshot) == _records(numbers)
    assert sorted(calls[: len(numbers)]) == sorted(numbers)
    assert sorted(calls[len(numbers) :]) == sorted(numbers)


@pytest.mark.parametrize("table", ["bronze_train", "silver_gas_prices", "silver_quarantine"])
def test_the_writer_refuses_a_moved_table_before_it_touches_the_target(
    monkeypatch: pytest.MonkeyPatch, table: str
) -> None:
    """Through write_manifest: the second reading differs, and none of the four
    target-access functions is called."""
    numbers = _numbered()
    moved = NAMES.table(table)
    assert moved in numbers
    _lookups(
        monkeypatch,
        lambda call, name: numbers[name] + (1 if call > len(numbers) and name == moved else 0),
    )
    called = _recorders(monkeypatch)
    with pytest.raises(manifest.ManifestError, match="moved"):
        manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
    assert called == []


def test_the_writer_does_not_touch_the_target_when_a_late_lookup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The thirtieth lookup fails: the failure reaches the caller, and none of the four
    target-access functions is called."""
    numbers = _numbered()
    last = 2 * len(numbers)

    def answer(call: int, name: str) -> int:
        if call == last:
            raise RuntimeError("the history could not be read")
        return numbers[name]

    calls = _lookups(monkeypatch, answer)
    called = _recorders(monkeypatch)
    with pytest.raises(RuntimeError, match="could not be read"):
        manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
    assert len(calls) == last
    assert called == []


@pytest.mark.parametrize("given", ["", "   ", "manual"])
def test_the_writer_refuses_a_blank_id_and_the_settings_default(
    monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    """Refused before any history is looked up and before the target is touched."""
    calls = _lookups(monkeypatch, lambda _, __: 1)
    called = _recorders(monkeypatch)
    with pytest.raises(manifest.ManifestError, match="cannot be a manifest id"):
        manifest.write_manifest(NO_SPARK, NAMES, given)
    assert calls == []
    assert called == []


def test_a_target_without_the_six_columns_is_refused() -> None:
    """The six columns in their order pass. A column missing, one more, another type and
    another order are refused."""
    manifest.check_target(list(SIX))
    refused = (
        SIX[:-1],
        [*SIX, ("note", "string")],
        [*SIX[:2], ("bronze_version", "int"), *SIX[3:]],
        [SIX[1], SIX[0], *SIX[2:]],
    )
    for columns in nonempty(refused):
        with pytest.raises(manifest.ManifestError, match="not the six of a manifest"):
            manifest.check_target(columns)


def _row(**changed: object) -> Row:
    """One stored row as Spark gives it, built here without a session: a valid row with the
    named fields given other values."""
    fields: dict[str, object] = {
        "manifest_id": "batch-1",
        "source": "train",
        "bronze_version": 1,
        "silver_version": 2,
        "quarantine_version": 3,
    }
    assert set(changed) <= set(fields), changed
    return Row(**(fields | changed))


INVALID_ROWS = (
    _row(manifest_id=7),
    _row(manifest_id=None),
    _row(source=7),
    _row(bronze_version="03"),
    _row(bronze_version=None),
    _row(bronze_version=True),
    _row(silver_version="2"),
    _row(silver_version=2.0),
    _row(silver_version=2.5),
    _row(silver_version=True),
    _row(quarantine_version="3"),
    _row(quarantine_version=None),
    _row(quarantine_version=True),
)


def test_a_valid_stored_row_gives_a_record_of_two_texts_and_three_integers() -> None:
    """The record holds the row's five values, each of its exact type."""
    record = manifest.stored_record(_row())
    assert astuple(record) == ("batch-1", "train", 1, 2, 3)
    assert [type(value) for value in astuple(record)] == [str, str, int, int, int]


@pytest.mark.parametrize("row", INVALID_ROWS)
def test_a_stored_value_of_another_type_is_refused_and_not_converted(row: Row) -> None:
    """Thirteen rows, each with one value of another type: an integer or null in the id, an
    integer in the source, and text, null, a float (2.0 and 2.5) or a Boolean in a version."""
    with pytest.raises(manifest.ManifestError, match="not two texts and three integers"):
        manifest.stored_record(row)


def _collected(monkeypatch: pytest.MonkeyPatch, rows: list[Row]) -> None:
    """Let the real stored_versions run without a session: the Delta table it opens gives
    these rows from collect, whatever it filters and selects, and its column expression is a
    plain value."""
    chain = SimpleNamespace()
    chain.filter = lambda _: chain
    chain.select = lambda *_: chain
    chain.collect = lambda: list(rows)
    table = SimpleNamespace(toDF=lambda: chain)
    monkeypatch.setattr(manifest, "DeltaTable", SimpleNamespace(forName=lambda *_: table))
    monkeypatch.setattr(manifest, "fn", SimpleNamespace(col=lambda name: name))


def test_the_stored_rows_are_read_through_the_type_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """stored_versions itself, on collected rows: two valid rows give two sorted records of
    exact types, and one row with a version given as text is refused."""
    valid = [_row(source="train"), _row(source="client", bronze_version=5)]
    _collected(monkeypatch, valid)
    records = manifest.stored_versions(NO_SPARK, NAMES, "batch-1")
    assert [astuple(one) for one in records] == [
        ("batch-1", "client", 5, 2, 3),
        ("batch-1", "train", 1, 2, 3),
    ]
    for one in nonempty(records):
        assert [type(value) for value in astuple(one)] == [str, str, int, int, int]
    _collected(monkeypatch, [*valid, _row(source="gas_prices", bronze_version="03")])
    with pytest.raises(manifest.ManifestError, match="not two texts and three integers"):
        manifest.stored_versions(NO_SPARK, NAMES, "batch-1")


def _whole(manifest_id: str = "batch-1") -> Records:
    """Seven records, one per source, with different versions, sorted as the module sorts."""
    return sorted(
        manifest.SourceVersions(manifest_id, name, 10 + n, 20 + n, 30)
        for n, name in enumerate(SEVEN)
    )


def _with(rows: Records, at: int, column: str, value: int) -> Records:
    """The records with one of them given another number in the named version."""
    one = rows[at]
    versions = {
        "bronze_version": one.bronze_version,
        "silver_version": one.silver_version,
        "quarantine_version": one.quarantine_version,
    } | {column: value}
    changed = manifest.SourceVersions(
        one.manifest_id,
        one.source,
        versions["bronze_version"],
        versions["silver_version"],
        versions["quarantine_version"],
    )
    return sorted([*rows[:at], changed, *rows[at + 1 :]])


def _value(one: manifest.SourceVersions, column: str) -> int:
    """The number a record holds in the named version."""
    return {
        "bronze_version": one.bronze_version,
        "silver_version": one.silver_version,
        "quarantine_version": one.quarantine_version,
    }[column]


def test_an_id_that_holds_no_row_is_new_and_one_that_holds_the_same_rows_is_not() -> None:
    """No stored row: to be written. The very records that were found: they stand."""
    found = _whole()
    assert manifest.is_new(found, [], "batch-1") is True
    assert manifest.is_new(found, _whole(), "batch-1") is False


@pytest.mark.parametrize("column", ["bronze_version", "silver_version", "quarantine_version"])
@pytest.mark.parametrize("step", [-1, 1])
def test_stored_rows_with_one_other_version_are_refused(column: str, step: int) -> None:
    """One stored record holds, in one of the three versions, the number just below or just
    above what was found. Tried at each of the seven records."""
    found = _whole()
    for at in nonempty(range(len(found))):
        stored = _with(found, at, column, _value(found[at], column) + step)
        assert stored != found
        with pytest.raises(manifest.ManifestError, match="other versions"):
            manifest.is_new(found, stored, "batch-1")


def test_stored_rows_that_are_not_one_per_source_are_refused() -> None:
    """Six, eight and seven stored rows: a row missing, a row twice, one more row of an
    unexpected source, and, with seven rows, a row replaced by a copy of another row or by a
    row of an unexpected source. The unexpected row copies an existing row's versions."""
    found = _whole()
    stranger = replace(found[0], source="no_such_source")
    rosters = (
        found[1:],
        sorted([*found, found[3]]),
        sorted([*found, stranger]),
        sorted([*found[:2], found[0], *found[3:]]),
        sorted([*found[:2], stranger, *found[3:]]),
    )
    assert [len(stored) for stored in rosters] == [6, 8, 8, 7, 7]
    for stored in nonempty(rosters):
        with pytest.raises(manifest.ManifestError, match="not one per source"):
            manifest.is_new(found, stored, "batch-1")


def _around_the_merge(
    monkeypatch: pytest.MonkeyPatch,
    found: Records,
    before: Records,
    after: Records,
    columns: list[tuple[str, str]],
) -> list[str | Records]:
    """Replace the snapshot and target-access functions: the snapshot gives `found`, the
    target has `columns`, and a lookup of the stored records gives `before` until the insert
    stub has run and `after` from then on. Give the one ordered trace: "lookup" for each
    lookup, and a copy of the record list passed to the insert stub."""
    trace: list[str | Records] = []

    def stored(_: SparkSession, __: Names, ___: str) -> Records:
        inserted = any(not isinstance(step, str) for step in trace)
        trace.append("lookup")
        return list(after if inserted else before)

    def insert(_: SparkSession, __: Names, rows: Records) -> None:
        trace.append(list(rows))

    monkeypatch.setattr(manifest, "one_snapshot", lambda *_: list(found))
    monkeypatch.setattr(manifest, "create_manifest", lambda *_: None)
    monkeypatch.setattr(manifest, "target_columns", lambda *_: list(columns))
    monkeypatch.setattr(manifest, "stored_versions", stored)
    monkeypatch.setattr(manifest, "insert_new", insert)
    return trace


def _exact_types(records: Records) -> None:
    """Every record's five fields are two texts and three integers, by exact type."""
    kinds = (str, str, int, int, int)
    for one in nonempty(records):
        values = [getattr(one, field.name) for field in fields(one)]
        for value, kind in nonempty(list(zip(values, kinds, strict=True))):
            assert type(value) is kind, one


def test_a_new_id_is_inserted_once_and_the_records_read_back_are_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No row at the first lookup: one insert, then a second lookup, whose records are what
    the call returns."""
    found = _whole()
    trace = _around_the_merge(monkeypatch, found, [], _whole(), SIX)
    returned = manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
    assert returned == _whole()
    _exact_types(returned)
    assert trace == ["lookup", found, "lookup"]


def test_an_id_that_holds_its_rows_is_returned_without_an_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first lookup finds the seven rows: they are returned, with no insert and no
    second lookup."""
    found = _whole()
    trace = _around_the_merge(monkeypatch, found, _whole(), [], SIX)
    returned = manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
    assert returned == _whole()
    _exact_types(returned)
    assert trace == ["lookup"]


def test_a_second_lookup_that_does_not_give_the_records_read_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No row at the first lookup; after the insert stub the second lookup supplies different
    versions, a duplicate, or no rows. Each is refused."""
    found = _whole()
    cases: tuple[tuple[Records, str], ...] = (
        (_with(found, 2, "silver_version", 99), "other versions"),
        (sorted([*found, found[0]]), "not one per source"),
        ([], "no row after"),
    )
    for after, message in nonempty(cases):
        trace = _around_the_merge(monkeypatch, found, [], after, SIX)
        with pytest.raises(manifest.ManifestError, match=message):
            manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
        assert trace == ["lookup", found, "lookup"]


def test_the_writer_refuses_a_target_with_other_columns_before_it_looks_up_the_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The target lacks recorded_at: refused after the column check, with no lookup of stored
    records and no insert, although a lookup would give matching rows."""
    found = _whole()
    trace = _around_the_merge(monkeypatch, found, _whole(), _whole(), SIX[:-1])
    with pytest.raises(manifest.ManifestError, match="not the six of a manifest"):
        manifest.write_manifest(NO_SPARK, NAMES, "batch-1")
    assert trace == []


def test_the_entry_point_passes_the_run_id_and_logs_what_the_writer_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--run_id reaches the writer as the manifest id. The stand-in writer returns three
    records that differ in source and in all three versions and are not in registry order;
    one line is logged for each, in the order returned."""
    returned = [
        manifest.SourceVersions("550315892394120", "gas_prices", 41, 52, 63),
        manifest.SourceVersions("550315892394120", "train", 7, 8, 9),
        manifest.SourceVersions("550315892394120", "client", 15, 26, 37),
    ]
    passed: list[str] = []
    logged: list[str] = []

    def write(_: SparkSession, names: Names, manifest_id: str) -> Records:
        assert names == Names("made_up_catalog", "made_up")
        passed.append(manifest_id)
        return returned

    argv = ["--catalog=made_up_catalog", "--schema=made_up", "--run_id=550315892394120"]
    monkeypatch.setattr(manifest, "session", lambda: NO_SPARK)
    monkeypatch.setattr(manifest, "settings", lambda: settings(argv))
    monkeypatch.setattr(manifest, "write_manifest", write)
    monkeypatch.setattr(manifest, "log", logged.append)
    manifest.main()
    assert passed == ["550315892394120"]
    assert logged == [
        "manifest 550315892394120: gas_prices bronze 41, silver 52, quarantine 63",
        "manifest 550315892394120: train bronze 7, silver 8, quarantine 9",
        "manifest 550315892394120: client bronze 15, silver 26, quarantine 37",
    ]


@pytest.mark.parametrize("run_id", [[], ["--run_id=manual"], ["--run_id="], ["--run_id=  "]])
def test_the_entry_point_refuses_a_missing_a_default_and_a_blank_run_id(
    monkeypatch: pytest.MonkeyPatch, run_id: list[str]
) -> None:
    """With the real writer behind main: no history is looked up, the target is not touched,
    and nothing is logged."""
    argv = ["--catalog=made_up_catalog", "--schema=made_up", *run_id]
    logged: list[str] = []
    calls = _lookups(monkeypatch, lambda _, __: 1)
    called = _recorders(monkeypatch)
    monkeypatch.setattr(manifest, "session", lambda: NO_SPARK)
    monkeypatch.setattr(manifest, "settings", lambda: settings(argv))
    monkeypatch.setattr(manifest, "log", logged.append)
    with pytest.raises(manifest.ManifestError, match="cannot be a manifest id"):
        manifest.main()
    assert calls == []
    assert called == []
    assert logged == []
