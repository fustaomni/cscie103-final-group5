# tests/test_bronze_ingest.py
"""Check bronze: a staged file's rows with their lineage (A.15), the seven tables (B.3),
and that a bronze table is append only (B.13).

Each test writes small made-up CSVs in a temporary folder. The A.15 tests admit one file and
inspect the rows that come back, without writing a table. The B.3 and B.13 tests run the
bronze stream into Delta tables of a schema of their own. The tests need Java and the Delta
jars, which Spark fetches once and then keeps; they need no credentials.
"""

from __future__ import annotations

import csv
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import lakehouse
import pytest
from delta.tables import DeltaTable
from pyspark.errors import PySparkException, StreamingQueryException
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline import sources
from prosumers_pipeline.bronze.stream import (
    LINEAGE,
    RefusedFileError,
    admit,
    append_batch,
    listed_files,
    run_bronze_stream,
    sha256_of,
)
from prosumers_pipeline.checkpoints import RebuildNeededError
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import (
    CORRUPT,
    LOADED_AT,
    SOURCE_FILE,
    SOURCE_FILE_MODIFIED_AT,
    SOURCE_FILE_SHA256,
    SOURCES,
    TRAIN,
    Source,
)

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

# The columns of train.csv, in the file's order.
HEADER = (
    "county",
    "is_business",
    "product_type",
    "target",
    "is_consumption",
    "datetime",
    "data_block_id",
    "row_id",
    "prediction_unit_id",
)
# Made-up rows in the shape of train.csv. The second has no target, as some source rows do.
ROWS = (
    ("0", "0", "1", "0.713", "0", "2021-09-01 00:00:00", "0", "0", "0"),
    ("0", "0", "1", "", "1", "2021-09-01 00:00:00", "0", "1", "0"),
    ("11", "1", "3", "96.59", "1", "2021-09-01 01:00:00", "0", "2", "5"),
)
# Two different whole-second times, so the file time and the load time cannot be confused.
STAGED_AT = datetime(2026, 11, 19, 10, 0, 0)
LOADED = datetime(2026, 11, 25, 12, 0, 0)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


@pytest.fixture
def staged(tmp_path: Path) -> Path:
    """A staged train.csv holding HEADER and ROWS, last modified at STAGED_AT."""
    path = tmp_path / "train.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(ROWS)
    os.utime(path, (STAGED_AT.timestamp(), STAGED_AT.timestamp()))
    return path


def test_every_row_admitted_from_a_csv_carries_its_source_file_and_load_time(
    spark: SparkSession, staged: Path
) -> None:
    """Check each row's source file path, file modification time, and load time."""
    admitted = admit(spark, str(staged), LOADED)
    assert admitted.columns == [*HEADER, *LINEAGE], admitted.columns
    rows = nonempty(admitted.collect())
    files = {Path(unquote(urlparse(row[SOURCE_FILE]).path)) for row in rows}
    assert files == {staged}, files
    modified = {row[SOURCE_FILE_MODIFIED_AT] for row in rows}
    assert modified == {STAGED_AT}, modified
    loaded = {row[LOADED_AT] for row in rows}
    assert loaded == {LOADED}, loaded


def test_the_row_count_equals_the_rows_of_the_csv_file(spark: SparkSession, staged: Path) -> None:
    """Check that every data row of the file is admitted once, with its values as text."""
    with staged.open(newline="", encoding="utf-8") as handle:
        in_file = nonempty(list(csv.reader(handle))[1:])
    admitted = admit(spark, str(staged), LOADED)
    assert admitted.count() == len(in_file), admitted.count()
    rows = sorted(nonempty(admitted.collect()), key=lambda row: int(row["row_id"]))
    kept = [tuple(row[name] for name in HEADER) for row in rows]
    # Spark reads an empty field as a missing value, so "" in the file is None in the row.
    expected = [tuple(value or None for value in line) for line in in_file]
    assert kept == expected, kept


# --- B.3 and B.13: the bronze stream into Delta tables ---

ROWS_PER_SOURCE = 3


@dataclass(frozen=True)
class _Landed:
    """A lakehouse whose seven bronze tables were filled by one run of each bronze stream."""

    names: Names
    root: Path
    files: dict[str, Path]
    listed: dict[str, str]


def _land(
    spark: SparkSession, names: Names, root: Path, source: Source, listed: dict[str, str]
) -> None:
    """Run the source's bronze stream once over its landing folder."""
    run_bronze_stream(
        spark,
        source,
        landing=str(root / "landing" / source.name),
        table=names.table(source.bronze),
        checkpoint=str(root / "checkpoints" / source.bronze),
        listed=listed,
        auto_loader=False,
    )


@pytest.fixture(scope="module")
def landed(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Landed]:
    """Every source's made-up file, landed, listed in a manifest and loaded into bronze."""
    root = tmp_path_factory.mktemp("lakehouse")
    files = {
        source.name: lakehouse.write_csv(
            root / "landing" / source.name / source.file,
            source,
            [lakehouse.sample(source, n) for n in range(ROWS_PER_SOURCE)],
        )
        for source in SOURCES
    }
    listed = listed_files(
        [str(lakehouse.write_manifest(root / "manifest.toml", list(files.values())))]
    )
    with lakehouse.schema(spark) as names:
        for source in SOURCES:
            _land(spark, names, root, source, listed)
        yield _Landed(names, root, files, listed)


def test_every_source_lands_in_its_own_bronze_delta_table_with_its_lineage(
    spark: SparkSession, landed: _Landed
) -> None:
    """Check each of the 7 tables: its name, its text columns, and the lineage of every row."""
    assert len(SOURCES) == 7, [one.name for one in SOURCES]
    assert len({one.bronze for one in SOURCES}) == 7, [one.bronze for one in SOURCES]
    for source in nonempty(SOURCES):
        table = spark.table(landed.names.table(source.bronze))
        assert table.columns == [*source.header, CORRUPT, *sources.BRONZE_LINEAGE], table.columns
        types = {field.name: field.dataType.simpleString() for field in table.schema.fields}
        assert {types[name] for name in (*source.header, CORRUPT)} == {"string"}, types
        rows = nonempty(table.collect())
        file = landed.files[source.name]
        assert {Path(unquote(urlparse(row[SOURCE_FILE]).path)) for row in rows} == {file}, source
        assert {row[SOURCE_FILE_SHA256] for row in rows} == {sha256_of(file)}, source.name
        assert all(row[SOURCE_FILE_MODIFIED_AT] is not None for row in nonempty(rows)), source.name
        assert all(row[LOADED_AT] is not None for row in nonempty(rows)), source.name


def test_bronze_delta_rows_equal_the_admitted_file_rows_per_source(
    spark: SparkSession, landed: _Landed
) -> None:
    """Check that each table holds the file's rows as text, and that a rerun adds none."""
    for source in nonempty(SOURCES):
        with landed.files[source.name].open(newline="", encoding="utf-8") as handle:
            in_file = nonempty(list(csv.reader(handle))[1:])
        table = landed.names.table(source.bronze)
        kept = sorted(
            tuple(row[name] for name in source.header) for row in spark.table(table).collect()
        )
        assert kept == sorted(tuple(line) for line in in_file), (source.name, kept)
        _land(spark, landed.names, landed.root, source, landed.listed)
        assert spark.table(table).count() == len(in_file), source.name


def test_a_malformed_row_keeps_its_raw_line_and_file_metadata(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check that a row with a missing or an extra field keeps its raw line and its lineage."""
    good = ",".join(lakehouse.sample(TRAIN, 0)[name] for name in TRAIN.header)
    short = "0,0,1,5.0,1"
    long = good + ",one-field-too-many"
    file = tmp_path / "landing" / TRAIN.name / TRAIN.file
    file.parent.mkdir(parents=True)
    file.write_text("\n".join([",".join(TRAIN.header), good, short, long]) + "\n", encoding="utf-8")
    listed = listed_files([str(lakehouse.write_manifest(tmp_path / "manifest.toml", [file]))])
    with lakehouse.schema(spark) as names:
        _land(spark, names, tmp_path, TRAIN, listed)
        rows = nonempty(spark.table(names.table(TRAIN.bronze)).collect())
        assert len(rows) == 3, rows
        assert sorted(str(row[CORRUPT]) for row in rows) == sorted(["None", short, long]), rows
        assert {row[SOURCE_FILE_SHA256] for row in rows} == {sha256_of(file)}, rows
        assert all(row[SOURCE_FILE].endswith(TRAIN.file) for row in nonempty(rows)), rows


def test_a_file_whose_header_differs_is_refused(spark: SparkSession, tmp_path: Path) -> None:
    """Check that a listed file with other columns stops the batch and appends nothing."""
    swapped = (TRAIN.header[1], TRAIN.header[0], *TRAIN.header[2:])
    row = lakehouse.sample(TRAIN, 0)
    file = tmp_path / "landing" / TRAIN.name / TRAIN.file
    file.parent.mkdir(parents=True)
    with file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(swapped)
        writer.writerow([row[name] for name in swapped])
    listed = listed_files([str(lakehouse.write_manifest(tmp_path / "manifest.toml", [file]))])
    with lakehouse.schema(spark) as names:
        with pytest.raises(StreamingQueryException, match="declares others"):
            _land(spark, names, tmp_path, TRAIN, listed)
        assert spark.table(names.table(TRAIN.bronze)).count() == 0


def test_a_file_the_manifest_does_not_match_is_refused(spark: SparkSession, tmp_path: Path) -> None:
    """Check that a file with other bytes, or one no manifest lists, appends nothing.

    The refused file stops the stream on every run until a manifest lists it; then it loads.
    """
    file = lakehouse.write_csv(
        tmp_path / "landing" / TRAIN.name / TRAIN.file, TRAIN, [lakehouse.sample(TRAIN, 0)]
    )
    with lakehouse.schema(spark) as names:
        with pytest.raises(StreamingQueryException, match="the manifest records"):
            _land(spark, names, tmp_path, TRAIN, {file.name: lakehouse.MADE_UP_SHA256})
        with pytest.raises(StreamingQueryException, match="no manifest lists it"):
            _land(spark, names, tmp_path, TRAIN, {})
        assert spark.table(names.table(TRAIN.bronze)).count() == 0
        _land(spark, names, tmp_path, TRAIN, {file.name: sha256_of(file)})
        assert spark.table(names.table(TRAIN.bronze)).count() == 1


def test_a_batch_is_appended_whole_once_or_not_at_all(spark: SparkSession, tmp_path: Path) -> None:
    """Check three properties of a batch: all or nothing, empty files ignored, replay safe.

    One refused file among good ones appends nothing of the batch. A header-only file brings
    no row, so it is neither checked nor appended. A batch that is written twice under the
    same batch number is appended once.
    """
    landing = tmp_path / "landing" / TRAIN.name
    good = lakehouse.write_csv(landing / TRAIN.file, TRAIN, [lakehouse.sample(TRAIN, 0)])
    unlisted = lakehouse.write_csv(landing / "extra.csv", TRAIN, [lakehouse.sample(TRAIN, 1)])
    listed = {good.name: sha256_of(good)}
    with lakehouse.schema(spark) as names:
        table = names.table(TRAIN.bronze)
        with pytest.raises(StreamingQueryException, match="no manifest lists it"):
            _land(spark, names, tmp_path, TRAIN, listed)
        assert spark.table(table).count() == 0
        # The refused file is removed and a header-only file, which no manifest lists, lands.
        unlisted.unlink()
        lakehouse.write_csv(landing / "header_only.csv", TRAIN, [])
        _land(spark, names, tmp_path, TRAIN, listed)
        assert spark.table(table).count() == 1
        # The same batch number again: Delta skips what the stream has already committed.
        write = append_batch(TRAIN, table, listed, "bronze-replay-test")
        frame = spark.table(table).drop(SOURCE_FILE_SHA256, LOADED_AT)
        write(frame, 7)
        write(frame, 7)
        assert spark.table(table).count() == 2


def test_a_new_checkpoint_on_a_table_that_holds_rows_is_refused(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check that the table and its checkpoint are rebuilt together or not at all.

    With the table kept, Delta would skip the first batches of a new checkpoint, and a file
    landed since would be recorded as read without being loaded.
    """
    landing = tmp_path / "landing" / TRAIN.name
    first = lakehouse.write_csv(landing / TRAIN.file, TRAIN, [lakehouse.sample(TRAIN, 0)])
    with lakehouse.schema(spark) as names:
        _land(spark, names, tmp_path, TRAIN, {first.name: sha256_of(first)})
        second = lakehouse.write_csv(landing / "later.csv", TRAIN, [lakehouse.sample(TRAIN, 1)])
        listed = {first.name: sha256_of(first), second.name: sha256_of(second)}
        with pytest.raises(RebuildNeededError, match="rebuild the table with its checkpoint"):
            run_bronze_stream(
                spark,
                TRAIN,
                landing=str(landing),
                table=names.table(TRAIN.bronze),
                checkpoint=str(tmp_path / "checkpoints" / "another"),
                listed=listed,
                auto_loader=False,
            )
        assert spark.table(names.table(TRAIN.bronze)).count() == 1
        # The checkpoint that wrote the table goes on, and loads the new file.
        _land(spark, names, tmp_path, TRAIN, listed)
        assert spark.table(names.table(TRAIN.bronze)).count() == 2
        # The reverse case: the table is created again and its checkpoint is kept. The files
        # the checkpoint records as read would never be loaded into the new table.
        spark.sql(f"DROP TABLE {names.table(TRAIN.bronze)}")
        with pytest.raises(RebuildNeededError, match="created again"):
            _land(spark, names, tmp_path, TRAIN, listed)


def test_the_manifests_are_read_into_one_list_of_names(tmp_path: Path) -> None:
    """Check listed_files: digests in lower case, an empty manifest, and a name listed twice."""
    one, two, empty = (tmp_path / name for name in ("one.toml", "two.toml", "empty.toml"))
    one.write_text('[[files]]\nname = "a.csv"\nsha256 = "ABCDEF"\n', encoding="utf-8")
    two.write_text('[[files]]\nname = "b.csv"\nsha256 = "012345"\n', encoding="utf-8")
    empty.write_text('contract = "replay-manifest/v1"\n', encoding="utf-8")
    listed = listed_files([str(one), str(two), str(empty)])
    assert listed == {"a.csv": "abcdef", "b.csv": "012345"}, listed
    assert listed_files([]) == {}
    two.write_text('[[files]]\nname = "a.csv"\nsha256 = "999999"\n', encoding="utf-8")
    with pytest.raises(RefusedFileError, match="two different SHA-256 values"):
        listed_files([str(one), str(two)])


def test_a_landing_root_that_does_not_exist_is_a_wrong_path(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check that only the source's own folder is created: a missing root stops the run."""
    with lakehouse.schema(spark) as names:
        with pytest.raises(FileNotFoundError):
            run_bronze_stream(
                spark,
                TRAIN,
                landing=str(tmp_path / "no-such-root" / TRAIN.name),
                table=names.table(TRAIN.bronze),
                checkpoint=str(tmp_path / "checkpoint"),
                listed={},
                auto_loader=False,
            )
        assert not (tmp_path / "no-such-root").exists()


def test_a_bronze_delta_table_refuses_an_update_or_delete(
    spark: SparkSession, landed: _Landed
) -> None:
    """Check that bronze is append only: UPDATE and DELETE are refused, an append is not."""
    name = landed.names.table(TRAIN.bronze)
    before = spark.table(name).count()
    assert before == ROWS_PER_SOURCE, before
    with pytest.raises(PySparkException, match="DELTA_CANNOT_MODIFY_APPEND_ONLY"):
        DeltaTable.forName(spark, name).update(set={"target": "'9'"})
    with pytest.raises(PySparkException, match="DELTA_CANNOT_MODIFY_APPEND_ONLY"):
        DeltaTable.forName(spark, name).delete()
    assert spark.table(name).count() == before
    # A correction from the source arrives as a new row with a higher block.
    lakehouse.append_bronze(spark, TRAIN, name, [lakehouse.sample(TRAIN, 0, block=2, value=7.0)])
    assert spark.table(name).count() == before + 1
