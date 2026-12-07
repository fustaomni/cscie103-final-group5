# tests/test_pinned_reads.py
"""Check, without starting a Spark session, how the next two tasks after the manifest task
read by it: which stored rows are accepted, which version each table gets, what a read with
a version map asks Spark for, and that the dispositions and gold_merge entry points look
the manifest up before reading silver or creating output tables and hand its versions on
(INT-004).

The seven source names are written out, and the test constructs the fifteen expected table
names. That a MERGE by a version map reads silver train as it was at its version is checked
in local Spark, in test_gold_merge.py.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import cast

import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.bronze import manifest
from prosumers_pipeline.gold import fact
from prosumers_pipeline.gold import job as gold_job
from prosumers_pipeline.quality import completeness, joins
from prosumers_pipeline.quality import job as quality_job
from prosumers_pipeline.runtime import Names

type Records = list[manifest.SourceVersions]
type Versions = Mapping[str, int] | None
type Held = Mapping[tuple[str | None, str, str], Records]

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
SIX = [
    ("manifest_id", "string"),
    ("source", "string"),
    ("bronze_version", "bigint"),
    ("silver_version", "bigint"),
    ("quarantine_version", "bigint"),
    ("recorded_at", "timestamp"),
]
# The three silver tables the two tasks read, in the order check_joins and fact_rows read them.
THREE = ("silver_train", "silver_electricity_prices", "silver_gas_prices")
PINNED = {"silver_train": 4, "silver_electricity_prices": 5, "silver_gas_prices": 6}


class _StopError(Exception):
    """Raised by a stand-in at the named operation."""


def _whole(manifest_id: str = "batch-1", base: int = 0) -> Records:
    """Seven records, one per source, with a different bronze and silver version each and
    one quarantine version, sorted as the module sorts. `base` is added to every version."""
    return sorted(
        manifest.SourceVersions(manifest_id, name, base + 10 + n, base + 20 + n, base + 30)
        for n, name in enumerate(SEVEN)
    )


def _fifteen(base: int = 0) -> dict[str, int]:
    """The version of each of the fifteen tables, worked out from the numbers _whole gives
    its records: bronze 10 to 16 and silver 20 to 26 in the order of SEVEN, and 30 for the
    quarantine, each plus `base`."""
    expected = {"silver_quarantine": base + 30}
    for n, name in enumerate(SEVEN):
        expected[f"bronze_{name}"] = base + 10 + n
        expected[f"silver_{name}"] = base + 20 + n
    return expected


def _target(
    monkeypatch: pytest.MonkeyPatch,
    columns: list[tuple[str, str]],
    held: Held,
    called: list[object] | None = None,
) -> list[object]:
    """Replace the two target reads recorded_manifest makes. The columns stub returns the
    supplied columns. The rows stub looks up catalog, schema and manifest id. The columns stub
    records the names it was asked with, the rows stub the names and the id, in the list
    given or in a new one. Give that list."""
    calls: list[object] = [] if called is None else called

    def target_columns(_: SparkSession, names: Names) -> list[tuple[str, str]]:
        calls.append(("columns", names))
        return list(columns)

    def stored_versions(_: SparkSession, names: Names, manifest_id: str) -> Records:
        calls.append(("rows", names, manifest_id))
        return list(held.get((names.catalog, names.schema, manifest_id), []))

    monkeypatch.setattr(manifest, "target_columns", target_columns)
    monkeypatch.setattr(manifest, "stored_versions", stored_versions)
    return calls


def _one(stored: Records) -> Held:
    """A store that holds these records under the test names and the id batch-1."""
    return {(NAMES.catalog, NAMES.schema, "batch-1"): stored}


def test_an_id_that_holds_one_row_per_source_gives_its_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The seven stored records come back as they are, after the columns were checked."""
    called = _target(monkeypatch, SIX, _one(_whole()))
    assert manifest.recorded_manifest(NO_SPARK, NAMES, "batch-1") == _whole()
    assert called == [("columns", NAMES), ("rows", NAMES, "batch-1")]


def test_an_id_without_a_complete_manifest_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """No row, six rows, a row twice, seven rows with one unexpected source, and seven rows
    with one source twice and another absent: each roster is refused."""
    whole = _whole()
    stranger = replace(whole[0], source="no_such_source")
    twice = replace(whole[2], source=whole[1].source)
    rosters: tuple[Records, ...] = (
        [],
        whole[1:],
        sorted([*whole, whole[3]]),
        sorted([stranger, *whole[1:]]),
        sorted([*whole[:2], twice, *whole[3:]]),
    )
    assert [len(stored) for stored in rosters] == [0, 6, 8, 7, 7]
    assert whole[2].source not in {one.source for one in rosters[4]}
    assert [one.source for one in rosters[4]].count(whole[1].source) == 2
    for stored in nonempty(rosters):
        _target(monkeypatch, SIX, _one(stored))
        with pytest.raises(manifest.ManifestError, match="no complete manifest to read by"):
            manifest.recorded_manifest(NO_SPARK, NAMES, "batch-1")


@pytest.mark.parametrize("given", ["", "   ", "manual"])
def test_a_blank_id_and_the_settings_default_are_refused_before_the_target_is_read(
    monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    """The id is checked first: neither target read is made."""
    called = _target(monkeypatch, SIX, _one(_whole()))
    with pytest.raises(manifest.ManifestError, match="cannot be a manifest id"):
        manifest.recorded_manifest(NO_SPARK, NAMES, given)
    assert called == []


def test_a_target_with_other_columns_is_refused_before_its_rows_are_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Five of the six columns: the rows are not read."""
    called = _target(monkeypatch, SIX[:-1], _one(_whole()))
    with pytest.raises(manifest.ManifestError, match="not the six of a manifest"):
        manifest.recorded_manifest(NO_SPARK, NAMES, "batch-1")
    assert called == [("columns", NAMES)]


def test_each_of_the_fifteen_tables_gets_its_own_version() -> None:
    """The expected versions are worked out in _fifteen from the records' numbers: bronze 10
    to 16, silver 20 to 26 in the order of SEVEN, and 30 for the quarantine. Every version
    in the map is an integer by exact type."""
    expected = _fifteen()
    assert len(expected) == 15
    assert len(set(expected.values())) == 15
    mapped = manifest.pinned_versions(_whole())
    assert mapped == expected
    for version in nonempty(list(mapped.values())):
        assert type(version) is int, mapped


@pytest.mark.parametrize("position", range(len(SEVEN)))
def test_a_silver_version_is_taken_from_its_own_field(position: int) -> None:
    """In the records above every silver version is its bronze version plus ten. Changing one
    synthetic record's silver version changes only its entry in the returned map, for each of
    the seven sources."""
    whole = _whole()
    other = [*whole[:position], replace(whole[position], silver_version=99), *whole[position + 1 :]]
    table = f"silver_{whole[position].source}"
    assert _fifteen()[table] != 99
    assert manifest.pinned_versions(other) == _fifteen() | {table: 99}


def test_records_that_disagree_on_the_quarantine_version_are_refused() -> None:
    """One record with another quarantine version: there is no one version to read at."""
    whole = _whole()
    mixed = [replace(whole[0], quarantine_version=31), *whole[1:]]
    with pytest.raises(manifest.ManifestError, match="2 quarantine versions, not one"):
        manifest.pinned_versions(mixed)


class _Reader:
    """A stand-in for the reader a session gives: it records the option set and the table
    asked for, and gives back a marker in place of a frame."""

    def __init__(self, calls: list[tuple[object, ...]]) -> None:
        self.calls = calls

    def option(self, key: str, value: object) -> _Reader:
        self.calls.append(("option", key, value))
        return self

    def table(self, name: str) -> tuple[str, str]:
        self.calls.append(("reader.table", name))
        return "from the reader", name


class _Session:
    """A stand-in for the session. Asking it for its reader and asking it for a table are
    recorded as different calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    @property
    def read(self) -> _Reader:
        self.calls.append(("read",))
        return _Reader(self.calls)

    def table(self, name: str) -> tuple[str, str]:
        self.calls.append(("session.table", name))
        return "from the session", name


def _asked(
    table: str, versions: Versions, names: Names = NAMES
) -> tuple[object, list[tuple[object, ...]]]:
    """What read_pinned gives for the table on a new stand-in session, and the calls the
    session and its reader recorded."""
    session = _Session()
    given: object = manifest.read_pinned(cast("SparkSession", session), names, table, versions)
    return given, session.calls


# The four tables the two tasks read by the manifest, each with its own version, one of them
# version 0, and silver train again under the test schema in each of two catalogs.
READS = [
    (NAMES, "silver_train", 4),
    (NAMES, "silver_electricity_prices", 5),
    (NAMES, "silver_gas_prices", 6),
    (NAMES, "silver_quarantine", 0),
    (Names("one_catalog", NAMES.schema), "silver_train", 4),
    (Names("another_catalog", NAMES.schema), "silver_train", 4),
]


@pytest.mark.parametrize(("names", "table", "version"), READS)
def test_a_read_with_versions_asks_for_that_version_of_the_table(
    names: Names, table: str, version: int
) -> None:
    """With a version map, the session's reader is asked for the name that names.table gives
    for the table, with versionAsOf set to the table's number, an integer by exact type.
    When passed None, the session is asked for that name and its reader is not used."""
    versions = {**PINNED, "silver_quarantine": 0}
    name = names.table(table)
    given, calls = _asked(table, versions, names)
    assert given == ("from the reader", name)
    assert calls == [("read",), ("option", "versionAsOf", version), ("reader.table", name)]
    assert type(calls[1][2]) is int
    given, calls = _asked(table, None, names)
    assert given == ("from the session", name)
    assert calls == [("session.table", name)]
    assert len({names.table("silver_train") for names, _, _ in READS}) == 3


@pytest.mark.parametrize(
    ("table", "versions"),
    [
        ("silver_train", {}),
        ("silver_client", PINNED),
        ("silver_train", Counter[str]()),
        ("silver_train", defaultdict[str, int](int)),
    ],
)
def test_a_table_the_versions_do_not_name_is_an_error_before_any_read(
    table: str, versions: Mapping[str, int]
) -> None:
    """An empty map, a map that names other tables, and two mappings that would supply 0 for
    a missing key: KeyError, and neither the session nor its reader was asked for anything."""
    session = _Session()
    with pytest.raises(KeyError, match=table):
        manifest.read_pinned(cast("SparkSession", session), NAMES, table, versions)
    assert session.calls == []
    assert table not in versions


class _Frame:
    """A stand-in frame: select gives the frame back. Looking up an unimplemented frame
    operation stops the helper call, with the frame's owner and the operation's name, before
    its arguments are evaluated. A test so sees which frame was asked for what."""

    def __init__(self, owner: str) -> None:
        self.owner = owner

    def select(self, *_: object) -> _Frame:
        return self

    def __getattr__(self, operation: str) -> object:
        raise _StopError(f"{self.owner}.{operation}")


def _copy(versions: Versions) -> dict[str, int] | None:
    """An independent copy of a version map, taken at the moment a stand-in records it. Every
    version in the copy must be an integer by exact type."""
    if versions is None:
        return None
    snapshot = dict(versions)
    for version in nonempty(list(snapshot.values())):
        assert type(version) is int, snapshot
    return snapshot


def _column() -> SimpleNamespace:
    """A stand-in column expression: alias and cast give it back."""
    column = SimpleNamespace()
    column.alias = lambda _: column
    column.cast = lambda _: column
    return column


def test_the_join_checks_read_the_three_silver_tables_with_the_versions_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """check_joins asks read_pinned for the three tables, each with the names and the
    versions it was given, before withColumn is looked up on the train frame (stand-ins;
    the helper call stops at that lookup)."""
    given, expected = dict(PINNED), dict(PINNED)
    asked: list[tuple[Names, str, Versions]] = []

    def read(_: SparkSession, names: Names, table: str, versions: Versions) -> _Frame:
        asked.append((names, table, _copy(versions)))
        return _Frame(table)

    monkeypatch.setattr(joins, "read_pinned", read)
    monkeypatch.setattr(joins, "fn", SimpleNamespace(col=lambda _: _column()))
    with pytest.raises(_StopError, match=r"^silver_train\.withColumn$"):
        joins.check_joins(NO_SPARK, NAMES, given)
    assert asked == [(NAMES, table, expected) for table in THREE]
    assert given == expected


def test_completeness_reads_silver_train_twice_with_the_versions_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """completeness_rows asks read_pinned for silver train with the names and the versions
    it was given, once for the first business date and once for the slots received
    (stand-ins; the helper call stops when withColumn is looked up on the second frame)."""
    given, expected = dict(PINNED), dict(PINNED)
    asked: list[tuple[Names, str, Versions]] = []
    first = SimpleNamespace(
        agg=lambda _: SimpleNamespace(collect=lambda: [[date(2026, 1, 1)]]),
    )

    def read(_: SparkSession, names: Names, table: str, versions: Versions) -> object:
        asked.append((names, table, _copy(versions)))
        return first if len(asked) == 1 else _Frame("the second frame")

    column = _column()
    monkeypatch.setattr(completeness, "read_pinned", read)
    monkeypatch.setattr(
        completeness, "fn", SimpleNamespace(col=lambda _: column, min=lambda _: column)
    )
    monkeypatch.setattr(completeness, "_expected", lambda *_: {})
    with pytest.raises(_StopError, match=r"^the second frame\.withColumn$"):
        completeness.completeness_rows(
            NO_SPARK,
            NAMES,
            as_of=date(2026, 1, 3),
            reconciled_at=datetime(2026, 1, 3, tzinfo=UTC),
            versions=given,
        )
    assert asked == [(NAMES, "silver_train", expected), (NAMES, "silver_train", expected)]
    assert given == expected


def test_the_fact_rows_read_the_three_silver_tables_with_the_versions_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """fact_rows asks read_pinned for the three tables, each with the names and the versions
    it was given, before train's energy aggregation, with the duplicate-key checks stubbed
    (stand-ins; the helper call stops when groupBy is looked up on the train frame)."""
    given, expected = dict(PINNED), dict(PINNED)
    asked: list[tuple[Names, str, Versions]] = []

    def read(_: SparkSession, names: Names, table: str, versions: Versions) -> _Frame:
        asked.append((names, table, _copy(versions)))
        return _Frame(table)

    monkeypatch.setattr(fact, "read_pinned", read)
    monkeypatch.setattr(fact, "one_row_per_key", lambda *_: None)
    monkeypatch.setattr(fact, "fn", SimpleNamespace(col=lambda _: _column()))
    with pytest.raises(_StopError, match=r"^silver_train\.groupBy$"):
        fact.fact_rows(NO_SPARK, NAMES, "run-7", given)
    assert asked == [(NAMES, table, expected) for table in THREE]
    assert given == expected


def test_the_merge_hands_its_versions_to_the_rows_it_computes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """merge_fact asks fact_rows for its source rows with the manifest id and the versions
    it was given, and hands what fact_rows gave, under the alias s, to the target's merge
    (stand-ins; the helper call stops when merge is called)."""
    given, expected = dict(PINNED), dict(PINNED)
    asked: list[tuple[Names, str, Versions]] = []
    merged: list[object] = []

    def rows(
        _: SparkSession, names: Names, manifest_id: str, versions: Versions
    ) -> SimpleNamespace:
        asked.append((names, manifest_id, _copy(versions)))
        return SimpleNamespace(alias=lambda name: ("the rows fact_rows gave", name))

    def merge(source: object, _: str) -> None:
        merged.append(source)
        raise _StopError("merge")

    target = SimpleNamespace(alias=lambda _: SimpleNamespace(merge=merge))
    monkeypatch.setattr(fact, "last_version", lambda *_: 0)
    monkeypatch.setattr(fact, "DeltaTable", SimpleNamespace(forName=lambda *_: target))
    monkeypatch.setattr(fact, "fact_rows", rows)
    with pytest.raises(_StopError, match="merge"):
        fact.merge_fact(NO_SPARK, NAMES, "run-7", given)
    assert asked == [(NAMES, "run-7", expected)]
    assert merged == [("the rows fact_rows gave", "s")]
    assert given == expected


def test_the_completeness_write_hands_its_versions_to_the_rows_it_computes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """write_completeness asks completeness_rows for its rows with the as-of date, the
    reconciliation timestamp and the versions it was given (stand-ins; the helper call stops
    at that call)."""
    given, expected = dict(PINNED), dict(PINNED)
    asked: list[tuple[Names, object, object, Versions]] = []
    day, moment = date(2026, 1, 3), datetime(2026, 1, 3, tzinfo=UTC)

    def rows(
        _: SparkSession,
        names: Names,
        *,
        as_of: date,
        reconciled_at: datetime,
        versions: Versions,
    ) -> list[object]:
        asked.append((names, as_of, reconciled_at, _copy(versions)))
        raise _StopError("completeness_rows")

    monkeypatch.setattr(completeness, "create_completeness", lambda *_: None)
    monkeypatch.setattr(completeness, "completeness_rows", rows)
    with pytest.raises(_StopError, match="completeness_rows"):
        completeness.write_completeness(
            NO_SPARK, NAMES, as_of=day, reconciled_at=moment, versions=given
        )
    assert asked == [(NAMES, day, moment, expected)]
    assert nonempty(expected)
    assert given == expected


# Five stored manifests that differ: two run ids under the test names, then the first id
# again under another schema, and under the test schema in each of two catalogs. Each entry:
# the names, the run id, and the number added to every version of that manifest.
RUNS = [
    (NAMES, "run-7", 0),
    (NAMES, "run-8", 100),
    (Names(None, "another_schema"), "run-7", 500),
    (Names("one_catalog", NAMES.schema), "run-7", 700),
    (Names("another_catalog", NAMES.schema), "run-7", 900),
]
HELD: Held = {
    (names.catalog, names.schema, run_id): _whole(run_id, base) for names, run_id, base in RUNS
}
# A run id the store holds no row for under the test names, and the settings' default.
NO_MANIFEST = "run-9"
DEFAULT_ID = "manual"


def _gold_task(monkeypatch: pytest.MonkeyPatch, run_id: str, names: Names = NAMES) -> list[object]:
    """Stub the data operations of the gold_merge entry point and record the listed calls in
    order. The manifest lookup is the module's own (pinned): its columns stub returns
    SIX, and its rows stub looks HELD up by catalog, schema and id. A stub that receives a
    version map records a copy of it, checked for exact integers when it is taken. Give the
    list the calls are recorded in."""
    trace: list[object] = []
    known = SimpleNamespace(names=names, county_map="/map.json", run_id=run_id)
    counts = SimpleNamespace(inserted=0, updated=0, deleted=0)

    def merge(_: object, given: Names, given_id: str, versions: Versions) -> SimpleNamespace:
        trace.append(("merge_fact", given, given_id, _copy(versions)))
        return counts

    def counties(_: str) -> dict[int, str]:
        trace.append("county_names")
        return {}

    _target(monkeypatch, SIX, HELD, trace)
    monkeypatch.setattr(gold_job, "session", lambda: NO_SPARK)
    monkeypatch.setattr(gold_job, "settings", lambda: known)
    monkeypatch.setattr(gold_job, "county_names", counties)
    monkeypatch.setattr(gold_job, "create_gold", lambda *_, **__: trace.append("create_gold"))
    monkeypatch.setattr(gold_job, "create_predictions", lambda *_: trace.append("predictions"))
    monkeypatch.setattr(gold_job, "apply_tags", lambda *_: trace.append("tags"))
    monkeypatch.setattr(gold_job, "merge_fact", merge)
    monkeypatch.setattr(gold_job, "write_dimensions", lambda *_: trace.append("dimensions"))
    monkeypatch.setattr(gold_job, "log", lambda _: None)
    monkeypatch.setattr(gold_job, "checkpoint", lambda _, *at: trace.append(("checkpoint", *at)))
    return trace


@pytest.mark.parametrize(("names", "run_id", "base"), RUNS)
def test_the_gold_task_looks_its_manifest_up_and_merges_by_its_versions(
    monkeypatch: pytest.MonkeyPatch, names: Names, run_id: str, base: int
) -> None:
    """The county-map stub is called before the lookup and the creation stubs after it. The
    lookup reads the target's columns with the settings' names, and its rows with those
    names and the settings' run id. The MERGE stub receives the fifteen versions the
    manifest under those names and that id holds, each an integer by exact type when it is
    received. The five manifests differ. Where the names carry a catalog, the tagging stub
    is called as well."""
    trace = _gold_task(monkeypatch, run_id, names)
    gold_job.main()
    assert trace == [
        "county_names",
        ("columns", names),
        ("rows", names, run_id),
        "create_gold",
        "predictions",
        *(["tags"] if names.catalog is not None else []),
        ("checkpoint", "gold", "before"),
        ("merge_fact", names, run_id, _fifteen(base)),
        "dimensions",
        ("checkpoint", "gold", "after"),
    ]
    assert len({tuple(sorted(_fifteen(added).items())) for _, _, added in RUNS}) == len(RUNS)


def test_the_gold_task_without_a_manifest_creates_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An id that holds no row is refused by the lookup after its two target reads: no table
    is created and the MERGE is not called."""
    trace = _gold_task(monkeypatch, NO_MANIFEST)
    with pytest.raises(manifest.ManifestError, match="run-9 holds 0 rows"):
        gold_job.main()
    assert trace == ["county_names", ("columns", NAMES), ("rows", NAMES, NO_MANIFEST)]


def test_the_gold_task_with_the_settings_default_id_reads_no_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The settings' default run id is refused before the target is read."""
    trace = _gold_task(monkeypatch, DEFAULT_ID)
    with pytest.raises(manifest.ManifestError, match="cannot be a manifest id"):
        gold_job.main()
    assert trace == ["county_names"]


def _quality_task(
    monkeypatch: pytest.MonkeyPatch, run_id: str, names: Names = NAMES
) -> list[object]:
    """Stub the data operations of the dispositions entry point and record the listed calls
    in order. The manifest lookup is the module's own (pinned): its columns stub returns
    SIX, and its rows stub looks HELD up by catalog, schema and id. A stub that receives a
    version map records a copy of it, checked for exact integers when it is taken. Give the
    list the calls are recorded in."""
    trace: list[object] = []
    known = SimpleNamespace(names=names, run_id=run_id)
    # The quarantine's rows, counted by source and rule: here no row, whatever is asked.
    counted = SimpleNamespace(collect=list)
    counted.groupBy = lambda *_: counted
    counted.count = lambda: counted
    counted.orderBy = lambda *_: counted

    def read(_: object, given: Names, table: str, versions: Versions) -> SimpleNamespace:
        trace.append(("read_pinned", given, table, _copy(versions)))
        return counted

    def check(_: object, given: Names, versions: Versions) -> tuple[()]:
        trace.append(("check_joins", given, _copy(versions)))
        return ()

    def write(_: object, given: Names, *, versions: Versions, **_keywords: object) -> None:
        trace.append(("write_completeness", given, _copy(versions)))

    _target(monkeypatch, SIX, HELD, trace)
    monkeypatch.setattr(quality_job, "session", lambda: NO_SPARK)
    monkeypatch.setattr(quality_job, "settings", lambda: known)
    monkeypatch.setattr(quality_job, "check_joins", check)
    monkeypatch.setattr(quality_job, "read_pinned", read)
    monkeypatch.setattr(quality_job, "write_completeness", write)
    monkeypatch.setattr(quality_job, "log", lambda _: None)
    return trace


@pytest.mark.parametrize(("names", "run_id", "base"), RUNS)
def test_the_dispositions_task_reads_by_its_manifest(
    monkeypatch: pytest.MonkeyPatch, names: Names, run_id: str, base: int
) -> None:
    """The lookup reads the target's columns with the settings' names, and its rows with
    those names and the settings' run id, before the join-check stub is called. The stubs
    of the join checks, of the quarantine read and of the completeness write each receive
    the fifteen versions the manifest under those names and that id holds, each an integer
    by exact type when it is received."""
    versions = _fifteen(base)
    trace = _quality_task(monkeypatch, run_id, names)
    quality_job.main()
    assert trace == [
        ("columns", names),
        ("rows", names, run_id),
        ("check_joins", names, versions),
        ("read_pinned", names, "silver_quarantine", versions),
        ("write_completeness", names, versions),
    ]


@pytest.mark.parametrize(
    ("run_id", "refusal", "target_reads"),
    [
        (NO_MANIFEST, "run-9 holds 0 rows", [("columns", NAMES), ("rows", NAMES, NO_MANIFEST)]),
        (DEFAULT_ID, "cannot be a manifest id", []),
    ],
)
def test_the_dispositions_task_without_a_manifest_checks_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, run_id: str, refusal: str, target_reads: list[object]
) -> None:
    """An id that holds no row, and the settings' default id: the lookup is refused before
    the join checks, the quarantine read and the completeness write."""
    trace = _quality_task(monkeypatch, run_id)
    with pytest.raises(manifest.ManifestError, match=refusal):
        quality_job.main()
    assert trace == target_reads
