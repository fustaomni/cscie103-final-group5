# src/prosumers_pipeline/bronze/manifest.py
"""The physical table versions observed under a run id, for the manifest stage (INT-004).

The task runs after ingest_silver. Under a manifest id it writes seven rows to
ops_batch_manifest, one per source: the latest version of the source's bronze table, of its
silver table and of silver_quarantine, each as its history gave it. This implementation uses
the settings' run_id as the manifest id. A blank id and the settings' default are refused.

ONE SNAPSHOT. The fifteen histories are read twice, and readings that differ are refused. For
continuing table histories, a version rises with every commit, so when the two readings
agree, every table stood at its version at the moment between them. A replacement table can
have the same numeric version. This module does not check its identity.

THE FIRST MANIFEST OF AN ID STANDS. For calls serialized on this id: a call for an id that
already holds its seven rows writes nothing. It returns the stored id, source and three
versions when they equal what the two completed readings gave, and is refused when they
differ. Rows of an id that are not exactly one per source are refused as well.

ONE MERGE submits the seven rows of a new id. The rows of the id are then read again and
must equal what the two readings gave, so a call returns the five projected values it read
at the validating lookup. A stored value of another type is refused, not converted.

What this module does not do. It does not record the forecast issue time or the two cutoffs
of the timeline's manifest, and it sets no task value. It does not tie a version to the
batch that committed it: it records what the histories give when the task runs. It does not
reserve an id for one caller. It checks the target's column names and types, not their
nullability, and it reads the target's schema and its rows in separate reads.
"""

from __future__ import annotations

from dataclasses import astuple, dataclass

from delta.tables import DeltaTable
from pyspark.sql import Row, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.runtime import Names, checkpoint, log, session, settings
from prosumers_pipeline.sources import QUARANTINE, SOURCES

MANIFEST = "ops_batch_manifest"
KEY = ("manifest_id", "source")
VERSIONS = ("bronze_version", "silver_version", "quarantine_version")
RECORDED_AT = "recorded_at"
# The six columns of ops_batch_manifest, in their order, each with its Spark type.
TARGET = (
    *((name, "string") for name in KEY),
    *((name, "bigint") for name in VERSIONS),
    (RECORDED_AT, "timestamp"),
)
COLUMNS = tuple(name for name, _ in TARGET)
# The run_id the settings hold when a task is given none.
NO_RUN_ID = "manual"


class ManifestError(RuntimeError):
    """The manifest of an id cannot be written or reused as it stands."""


@dataclass(frozen=True, order=True)
class SourceVersions:
    """The three table versions one manifest id holds for one source."""

    manifest_id: str
    source: str
    bronze_version: int
    silver_version: int
    quarantine_version: int


def refuse_no_id(manifest_id: str) -> None:
    """Refuse a blank id and the run_id the settings hold when a task is given none."""
    if not manifest_id.strip() or manifest_id == NO_RUN_ID:
        raise ManifestError(
            f"{manifest_id!r} cannot be a manifest id: it is blank or the settings' default"
        )


def create_manifest(spark: SparkSession, names: Names) -> None:
    """Create ops_batch_manifest when it is missing."""
    columns = ", ".join(f"{name} {kind.upper()} NOT NULL" for name, kind in TARGET)
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table(MANIFEST)} ({columns}) USING DELTA")


def target_columns(spark: SparkSession, names: Names) -> list[tuple[str, str]]:
    """The name and the type of each column ops_batch_manifest has now, in their order.

    The table is opened with DeltaTable.forName. target_columns raises on the Parquet target
    of the Spark test.
    """
    fields = DeltaTable.forName(spark, names.table(MANIFEST)).toDF().schema.fields
    return [(field.name, field.dataType.simpleString()) for field in fields]


def check_target(columns: list[tuple[str, str]]) -> None:
    """Refuse a table whose columns are not the six of a manifest, in their order."""
    if columns != list(TARGET):
        raise ManifestError(f"{MANIFEST} has the columns {columns}, not the six of a manifest")


def latest_version(spark: SparkSession, table: str) -> int:
    """The number of the latest commit in the table's history. An empty history is refused."""
    row = DeltaTable.forName(spark, table).history(1).select("version").first()
    if row is None:
        raise ManifestError(f"{table} has no commit, so there is no version of it to record")
    return int(row["version"])


def read_versions(spark: SparkSession, names: Names, manifest_id: str) -> list[SourceVersions]:
    """One entry per source: the latest version of each table when its history is read."""
    quarantine = latest_version(spark, names.table(QUARANTINE))
    return [
        SourceVersions(
            manifest_id=manifest_id,
            source=source.name,
            bronze_version=latest_version(spark, names.table(source.bronze)),
            silver_version=latest_version(spark, names.table(source.silver)),
            quarantine_version=quarantine,
        )
        for source in SOURCES
    ]


def one_snapshot(spark: SparkSession, names: Names, manifest_id: str) -> list[SourceVersions]:
    """The versions two readings in a row agree on. Readings that differ are refused."""
    first = read_versions(spark, names, manifest_id)
    again = read_versions(spark, names, manifest_id)
    if again != first:
        raise ManifestError(
            f"a table moved while the versions of {manifest_id} were read; nothing was written"
        )
    return first


def stored_record(row: Row) -> SourceVersions:
    """The record of one stored row. A key that is not text, or a version that is not an
    integer, is refused: no value is converted."""
    values = [row[name] for name in (*KEY, *VERSIONS)]
    kinds = (str, str, int, int, int)
    if any(type(value) is not kind for value, kind in zip(values, kinds, strict=True)):
        raise ManifestError(f"a stored row holds {values}, not two texts and three integers")
    return SourceVersions(*values)


def stored_versions(spark: SparkSession, names: Names, manifest_id: str) -> list[SourceVersions]:
    """The id, source and three versions of every row the table holds for the id, sorted.

    A row stored twice is given twice.
    """
    rows = (
        DeltaTable.forName(spark, names.table(MANIFEST))
        .toDF()
        .filter(fn.col("manifest_id") == manifest_id)
        .select(*KEY, *VERSIONS)
        .collect()
    )
    return sorted(stored_record(row) for row in rows)


def is_new(found: list[SourceVersions], stored: list[SourceVersions], manifest_id: str) -> bool:
    """True when the id holds no row yet. False when its stored rows stand as they are.

    found must contain the complete roster for this id. A different stored roster is refused,
    and so are stored rows that differ from what was found. Both lists are sorted.
    """
    if not stored:
        return True
    if [one.source for one in stored] != [one.source for one in found]:
        raise ManifestError(f"{manifest_id} holds {len(stored)} rows that are not one per source")
    if stored != found:
        raise ManifestError(
            f"{manifest_id} already holds a manifest with other versions; it stands"
        )
    return False


def insert_new(spark: SparkSession, names: Names, found: list[SourceVersions]) -> None:
    """Submit the rows in one MERGE that inserts a row only where its key holds none."""
    # The fields of SourceVersions stand in the order of the first five columns of TARGET.
    layout = ", ".join(f"{name} {kind}" for name, kind in TARGET if name != RECORDED_AT)
    rows = [astuple(one) for one in found]
    read = spark.createDataFrame(rows, layout).withColumn(RECORDED_AT, fn.current_timestamp())
    (
        DeltaTable.forName(spark, names.table(MANIFEST))
        .alias("m")
        .merge(read.alias("r"), " AND ".join(f"m.{name} = r.{name}" for name in KEY))
        .whenNotMatchedInsert(values={name: f"r.{name}" for name in COLUMNS})
        .execute()
    )


def write_manifest(spark: SparkSession, names: Names, manifest_id: str) -> list[SourceVersions]:
    """Record the versions of a new id, or return the records the id already holds.

    The records returned were read from the table and equal what the two readings gave.
    Refused: an id that is blank or the settings' default, readings that differ, a table that
    does not have the six columns, stored rows that are not exactly one per source, and
    records whose five projected values differ, at either target lookup, from what the two
    readings gave.
    """
    refuse_no_id(manifest_id)
    found = sorted(one_snapshot(spark, names, manifest_id))
    create_manifest(spark, names)
    check_target(target_columns(spark, names))
    stored = stored_versions(spark, names, manifest_id)
    if is_new(found, stored, manifest_id):
        insert_new(spark, names, found)
        # The validating lookup: what the id holds now is checked and returned.
        stored = stored_versions(spark, names, manifest_id)
        if is_new(found, stored, manifest_id):
            raise ManifestError(f"{manifest_id} holds no row after its MERGE")
    return stored


def main() -> None:
    """Run the manifest task of the daily job."""
    spark, known = session(), settings()
    checkpoint(known, "run_record", "before")
    stored = write_manifest(spark, known.names, known.run_id)
    checkpoint(known, "run_record", "after")
    for one in stored:
        log(
            f"manifest {one.manifest_id}: {one.source} bronze {one.bronze_version}, "
            f"silver {one.silver_version}, quarantine {one.quarantine_version}"
        )
