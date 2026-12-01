# tests/test_bronze.py
"""Check that bronze admits a staged file with its lineage and all of its rows (A.15).

Each test writes a small CSV in a temporary folder, admits it with a local Spark session,
and inspects the rows that come back. The tests need Java, but no external network access
and no credentials. They check the rows bronze would write, without writing a Delta table.
"""

from __future__ import annotations

import csv
import os
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.bronze.ingest import (
    LINEAGE,
    LOADED_AT,
    SOURCE_FILE,
    SOURCE_FILE_MODIFIED_AT,
    admit,
)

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
def spark(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SparkSession]:
    """One local Spark session for this module, with no UI, bound to the loopback address."""
    session = (
        SparkSession.builder.master("local[1]")
        .appName("test_bronze")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.warehouse.dir", str(tmp_path_factory.mktemp("warehouse")))
        .getOrCreate()
    )
    yield session
    session.stop()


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


def test_every_admitted_row_carries_its_source_file_and_load_time(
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


def test_the_row_count_equals_the_admitted_file_rows(spark: SparkSession, staged: Path) -> None:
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
