# src/prosumers_pipeline/bronze/stream.py
"""Bronze: one row per line of a source file, as text, with the file's identity (A.15, B.3).

admit() reads one staged CSV and adds its lineage (A.15). The bronze stream (B.3) does the
same for every new file of a source's landing folder, and before it appends anything it
checks each file that brings rows: the SHA-256 of the file's bytes must equal the value a
manifest lists for the file's name, and the file's first line must be the source's declared
columns. A batch with a file that fails either check stops, and nothing of it is appended.

A refused file stops the stream on every run until a manifest lists it or the file is removed.
Auto Loader replays the failed batch from its record of the batch's files and, by default,
fails on a file that is no longer there. The stream therefore reads with ignoreMissingFiles:
a removed file brings no row, and the stream goes on. Spark's plain file stream lists the
folder again and drops a removed file without the option; both ways out are tested there.

Bronze does not cast. Every source column is text, a row whose number of fields differs from
the header keeps its raw line in _corrupt_record, and the table is append only (B.13).
"""

from __future__ import annotations

import csv
import hashlib
import tomllib
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from itertools import chain
from pathlib import Path
from urllib.parse import unquote, urlparse

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.functions import col, create_map, current_timestamp, lit
from pyspark.sql.types import StringType, StructField, StructType

from prosumers_pipeline.checkpoints import RebuildNeededError, bind_table, is_new
from prosumers_pipeline.sources import (
    CORRUPT,
    LOADED_AT,
    SOURCE_FILE,
    SOURCE_FILE_MODIFIED_AT,
    SOURCE_FILE_SHA256,
    Source,
)

# The lineage admit() adds (A.15). The stream adds the file's SHA-256 as a fourth column.
LINEAGE = (SOURCE_FILE, SOURCE_FILE_MODIFIED_AT, LOADED_AT)
_CHUNK = 1 << 20


class RefusedFileError(Exception):
    """A landed file is not the file a manifest records, or not the columns its source declares."""


def admit(spark: SparkSession, path: str, loaded_at: datetime) -> DataFrame:
    """The rows of the staged CSV at path, with the lineage columns added.

    Spark supplies the file path and modification time per row through its _metadata column.
    loaded_at is passed in, so every row of one load carries the same load time.
    """
    staged = spark.read.option("header", "true").option("inferSchema", "false").csv(path)
    return staged.select(
        "*",
        col("_metadata.file_path").alias(SOURCE_FILE),
        col("_metadata.file_modification_time").alias(SOURCE_FILE_MODIFIED_AT),
        lit(loaded_at).alias(LOADED_AT),
    )


def listed_files(manifests: Sequence[str]) -> dict[str, str]:
    """The SHA-256 each manifest lists, by file name.

    A manifest is a TOML file with one [[files]] entry per file, each with name and sha256:
    the source manifest in Git, or the replay manifest landing:fetch lands beside a target's
    files (F.262), whose entries also name from_sha256. A name listed twice with two different
    values is refused, and a replay entry stands only for a name the source manifest lists at
    its from_sha256.
    """
    listed: dict[str, str] = {}
    # F.262: a replay entry names, as from_sha256, the digest Git lists for the file it was cut
    # from. Its own digest replaces that one only when the two agree; nothing else may add a name.
    derived: dict[str, tuple[str, str]] = {}
    # F.265: a block file names, as source, the file it was split from; any other cut is its own.
    cut_from: dict[str, str] = {}
    for manifest in manifests:
        document = tomllib.loads(Path(manifest).read_text(encoding="utf-8"))
        for entry in document.get("files", []):
            name, digest = str(entry["name"]), str(entry["sha256"]).lower()
            if "from_sha256" in entry:
                pair = (str(entry["from_sha256"]).lower(), digest)
                if derived.setdefault(name, pair) != pair:
                    raise RefusedFileError(f"{name} is derived two different ways")
                cut_from[name] = str(entry.get("source", name))
                continue
            # The source manifest's own check, kept line for line: older mutation specs anchor it.
            if listed.setdefault(name, digest) != digest:
                raise RefusedFileError(f"{name} is listed with two different SHA-256 values")
    # Judged against the source manifest alone, so a cut admitted first cannot stand in for it.
    sourced = dict(listed)
    for name, (origin, digest) in derived.items():
        if sourced.get(cut_from[name]) != origin:
            raise RefusedFileError(f"{name} is cut from {origin}, which no source manifest lists")
        listed[name] = digest
    return listed


def local_path(uri: str) -> Path:
    """The path at which the driver can open the file Spark names by this URI.

    Spark reports file:/tmp/x.csv for a local file and dbfs:/Volumes/... for a file in a
    volume; a volume is mounted on the driver at /Volumes/..., so the path is the URI's path.
    """
    return Path(unquote(urlparse(uri).path))


def sha256_of(path: Path) -> str:
    """The SHA-256 of the file's bytes, read in pieces so a large file is never held whole."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while piece := handle.read(_CHUNK):
            digest.update(piece)
    return digest.hexdigest()


def header_of(path: Path) -> tuple[str, ...]:
    """The column names in the file's first line."""
    with path.open(newline="", encoding="utf-8") as handle:
        return tuple(next(csv.reader(handle), ()))


def check_file(source: Source, path: Path, listed: Mapping[str, str]) -> str:
    """The file's SHA-256, once it equals the manifest's and the header is the declared one."""
    expected = listed.get(path.name)
    if expected is None:
        raise RefusedFileError(f"{path.name} brings rows and no manifest lists it")
    digest = sha256_of(path)
    if digest != expected:
        raise RefusedFileError(f"{path.name} has SHA-256 {digest}; the manifest records {expected}")
    header = header_of(path)
    if header != source.header:
        raise RefusedFileError(
            f"{path.name} has the columns {header}; {source.name} declares others"
        )
    return digest


def bronze_schema(source: Source) -> StructType:
    """Every source column as text, followed by the raw-line column."""
    return StructType([StructField(name, StringType()) for name in (*source.header, CORRUPT)])


def create_bronze(spark: SparkSession, source: Source, table: str) -> None:
    """Create the source's bronze table when it is missing, append only (B.13)."""
    columns = [f"`{name}` STRING" for name in (*source.header, CORRUPT)]
    columns += [
        f"`{SOURCE_FILE}` STRING",
        f"`{SOURCE_FILE_MODIFIED_AT}` TIMESTAMP",
        f"`{SOURCE_FILE_SHA256}` STRING",
        f"`{LOADED_AT}` TIMESTAMP",
    ]
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {table} ({', '.join(columns)}) USING DELTA "
        "TBLPROPERTIES ('delta.appendOnly' = 'true')"
    )


def append_batch(
    source: Source, table: str, listed: Mapping[str, str], app_id: str
) -> Callable[[DataFrame, int], None]:
    """The function the bronze stream calls for each batch of new rows.

    The append carries a fixed name for the stream and the batch number. Delta skips a number
    it has already committed under that name, so a batch replayed after a failure is appended
    once.
    """
    columns = [*source.header, CORRUPT, SOURCE_FILE, SOURCE_FILE_MODIFIED_AT]

    def write(batch: DataFrame, batch_id: int) -> None:
        uris = sorted(row[0] for row in batch.select(SOURCE_FILE).distinct().collect())
        if not uris:
            return
        digests = {uri: check_file(source, local_path(uri), listed) for uri in uris}
        digest_of = create_map(*chain.from_iterable((lit(k), lit(v)) for k, v in digests.items()))
        rows = batch.select(
            *[col(f"`{name}`") for name in columns],
            digest_of[col(SOURCE_FILE)].alias(SOURCE_FILE_SHA256),
            current_timestamp().alias(LOADED_AT),
        )
        (
            rows.write.format("delta")
            .mode("append")
            .option("txnAppId", app_id)
            .option("txnVersion", batch_id)
            .saveAsTable(table)
        )

    return write


def run_bronze_stream(
    spark: SparkSession,
    source: Source,
    *,
    landing: str,
    table: str,
    checkpoint: str,
    listed: Mapping[str, str],
    auto_loader: bool,
) -> None:
    """Append every new file of the source's landing folder to its bronze table, then stop.

    In the workspace the file stream is Auto Loader. Outside Databricks it is Spark's plain
    file stream, because Auto Loader does not exist there. The schema, the CSV options and
    the batch function are the same in both.
    """
    create_bronze(spark, source, table)
    # A source with no file yet still has a landing folder to list. Only the source's own
    # folder is created: a landing root that does not exist is a wrong path, and it fails.
    Path(landing).mkdir(exist_ok=True)
    # A new checkpoint restarts the batch numbers, and Delta skips a number the table has
    # already committed under the stream's name: with the table kept, the files of the first
    # batches would be recorded as read and never loaded. The two are rebuilt together.
    if is_new(checkpoint) and spark.table(table).limit(1).count():
        raise RebuildNeededError(
            f"{checkpoint} is new and {table} holds rows: rebuild the table with its checkpoint, "
            "and the silver stream of the source with them"
        )
    bind_table(spark, checkpoint, table)
    reader = (
        spark.readStream.schema(bronze_schema(source))
        .option("header", "true")
        .option("mode", "PERMISSIVE")
        .option("columnNameOfCorruptRecord", CORRUPT)
        # Removing a refused file is how it is withdrawn. Without this option Auto Loader
        # fails on every later run, because it replays the batch that named the file.
        .option("ignoreMissingFiles", "true")
    )
    if auto_loader:
        reader = reader.format("cloudFiles").option("cloudFiles.format", "csv")
    else:
        reader = reader.format("csv")
    files = reader.load(landing).select(
        "*",
        col("_metadata.file_path").alias(SOURCE_FILE),
        col("_metadata.file_modification_time").alias(SOURCE_FILE_MODIFIED_AT),
    )
    (
        files.writeStream.foreachBatch(append_batch(source, table, listed, f"bronze-{source.name}"))
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
