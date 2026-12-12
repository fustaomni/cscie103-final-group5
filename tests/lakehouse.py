# tests/lakehouse.py
"""What the data-layer tests share: one local Spark session with Delta, and made-up rows.

The session is created once per test process and never stopped, because the Delta jars are
put on the class path when the JVM starts: a session built later without them could not read
a Delta table. Every test works in a schema of its own, which it drops when it ends.

The rows are made up in the shape of each Enefit source. No row of a Kaggle file is here.
"""

from __future__ import annotations

import csv
import fcntl
import os
import sys
import tempfile
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as fn

from prosumers_pipeline.bronze.stream import create_bronze, sha256_of
from prosumers_pipeline.gold.fact import write_dimensions
from prosumers_pipeline.gold.tables import create_gold, create_predictions
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.silver.delta_stream import create_quarantine, create_silver
from prosumers_pipeline.sources import (
    BLOCK,
    CORRUPT,
    ELECTRICITY_PRICES,
    GAS_PRICES,
    LOADED_AT,
    QUARANTINE,
    SOURCE_FILE,
    SOURCE_FILE_MODIFIED_AT,
    SOURCE_FILE_SHA256,
    TRAIN,
    Source,
)

FIRST_HOUR = datetime(2021, 9, 1, 0, 0, 0)
MADE_UP_SHA256 = "0" * 64


def session() -> SparkSession:
    """The one local Spark session of this test process, with Delta, no UI, on loopback."""
    # Imported here, so that a caller with a session of its own needs only the made-up rows.
    from delta import configure_spark_with_delta_pip

    # The workers run the interpreter the tests run, whatever the environment names.
    os.environ["PYSPARK_PYTHON"] = sys.executable
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("data-layer-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.default.parallelism", "1")
        .config("spark.sql.session.timeZone", "UTC")
        # One JVM runs every spark-marked module in turn (F.138), and local mode's default 1g
        # heap ran out part-way through. Set before the JVM starts, as the Delta packages are.
        .config("spark.driver.memory", "4g")
        # The tables hold a few rows: a broadcast join saves nothing, and its build side is
        # what failed to fit.
        .config("spark.sql.autoBroadcastJoinThreshold", "-1")
        # The rows are few and the plans are wide: compiling each plan to Java costs more
        # than running it, and so does re-planning a join whose inputs hold three rows.
        .config("spark.sql.codegen.wholeStage", "false")
        .config("spark.sql.adaptive.enabled", "false")
        .config("spark.databricks.delta.merge.repartitionBeforeWrite.enabled", "false")
        .config("spark.databricks.delta.stats.collect", "false")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        )
        .config("spark.databricks.delta.snapshotPartitions", "1")
        .config("spark.sql.warehouse.dir", tempfile.mkdtemp(prefix="warehouse-"))
    )
    # ONE RESOLVER AT A TIME: every xdist worker resolves the Delta packages into one Ivy cache
    # when its JVM starts, and two at once leave a part file the other reads as empty
    # (SPARK-21507). The lock is held only while the session starts; closing it releases it.
    lock = Path(tempfile.gettempdir()) / "data-layer-tests-ivy.lock"
    with lock.open("a", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        return configure_spark_with_delta_pip(builder).getOrCreate()


@contextmanager
def schema(spark: SparkSession) -> Iterator[Names]:
    """A schema of its own for one test, dropped with everything in it when the test ends."""
    names = Names(None, f"t_{uuid.uuid4().hex[:12]}")
    spark.sql(f"CREATE SCHEMA `{names.schema}`")
    try:
        yield names
    finally:
        spark.sql(f"DROP SCHEMA `{names.schema}` CASCADE")


def hour(n: int) -> str:
    """The n-th hour after the first hour of the made-up data, as the files write an hour."""
    return (FIRST_HOUR + timedelta(hours=n)).strftime("%Y-%m-%d %H:%M:%S")


def day(n: int) -> str:
    """The n-th day after the first day of the made-up data, as the files write a date."""
    return (FIRST_HOUR + timedelta(days=n)).strftime("%Y-%m-%d")


def sample(source: Source, n: int, *, block: int = 1, value: float = 1.0) -> dict[str, str]:
    """One made-up, valid row of the source as text: the n-th key, at a block, with a value.

    Two rows with the same n have the same business key. value is written into every measure,
    so two rows of one key and block with different values are a conflict.
    """
    measures = {name: str(value) for name in source.header}
    row: dict[str, str]
    if source.name == "train":
        row = {
            "county": "0",
            "is_business": "0",
            "product_type": "1",
            "target": str(value),
            "is_consumption": "1",
            "datetime": hour(n),
            "row_id": str(n),
            "prediction_unit_id": "0",
        }
    elif source.name == "client":
        row = {"product_type": "1", "county": str(n), "eic_count": "10", "is_business": "0"}
        row |= {"installed_capacity": str(value), "date": day(0)}
    elif source.name == "electricity_prices":
        row = {"forecast_date": hour(n), "euros_per_mwh": str(value), "origin_date": hour(n - 24)}
    elif source.name == "gas_prices":
        row = {"forecast_date": day(n), "lowest_price_per_mwh": str(value)}
        row |= {"highest_price_per_mwh": str(value + 1), "origin_date": day(n - 1)}
    elif source.name == "forecast_weather":
        row = measures | {"latitude": "57.6", "longitude": "21.7", "origin_datetime": hour(2)}
        row |= {"hours_ahead": str(n + 1), "forecast_datetime": hour(n + 3)}
    elif source.name == "historical_weather":
        row = measures | {"datetime": hour(n), "latitude": "57.6", "longitude": "21.7"}
    else:
        row = {"county_name": f"County {value}", "longitude": f"{21.7 + n}", "latitude": "57.6"}
        row |= {"county": str(int(value))}
    if BLOCK in source.header:
        # historical_weather writes its block like 1.0; the other files write 1.
        row[BLOCK] = f"{block}.0" if source.name == "historical_weather" else str(block)
    return {name: row[name] for name in source.header}


def write_csv(path: Path, source: Source, rows: Sequence[Mapping[str, str]]) -> Path:
    """Write the rows as a CSV with the source's header, and return its path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(source.header)
        writer.writerows([row[name] for name in source.header] for row in rows)
    return path


def write_manifest(path: Path, files: Sequence[Path]) -> Path:
    """Write a manifest that lists each file with the SHA-256 of its bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = [f'[[files]]\nname = "{one.name}"\nsha256 = "{sha256_of(one)}"\n' for one in files]
    path.write_text('contract = "source-manifest/v1"\n\n' + "\n".join(entries), encoding="utf-8")
    return path


def bronze_frame(
    spark: SparkSession, source: Source, rows: Sequence[Mapping[str, str | None]]
) -> DataFrame:
    """Made-up rows in the shape of the source's bronze table.

    A row may carry _corrupt_record: the raw line bronze keeps for a malformed row.
    """
    names = (*source.header, CORRUPT)
    texts = [tuple(row.get(name) for name in names) for row in rows]
    frame = spark.createDataFrame(texts, ", ".join(f"`{name}` STRING" for name in names))
    return frame.select(
        "*",
        fn.lit("file:/made-up/" + source.file).alias(SOURCE_FILE),
        fn.current_timestamp().alias(SOURCE_FILE_MODIFIED_AT),
        fn.lit(MADE_UP_SHA256).alias(SOURCE_FILE_SHA256),
        fn.current_timestamp().alias(LOADED_AT),
    )


def append_bronze(
    spark: SparkSession, source: Source, table: str, rows: Sequence[Mapping[str, str | None]]
) -> None:
    """Append made-up rows to the source's bronze table, as the bronze stream would.

    The silver tests start here, so that each one runs the stream it is about and no other.
    """
    create_bronze(spark, source, table)
    bronze_frame(spark, source, rows).write.format("delta").mode("append").saveAsTable(table)


def insert(spark: SparkSession, table: str, rows: Sequence[Mapping[str, object]]) -> None:
    """Append rows, given as text or None per column, to a table, cast to its column types."""
    target = spark.table(table).schema
    columns = [field.name for field in target.fields]
    texts = [
        tuple(None if row.get(name) is None else str(row[name]) for name in columns) for row in rows
    ]
    frame = spark.createDataFrame(texts, ", ".join(f"`{name}` STRING" for name in columns))
    frame.select(
        *[
            fn.col(f"`{field.name}`").cast(field.dataType).alias(field.name)
            for field in target.fields
        ]
    ).write.format("delta").mode("append").saveAsTable(table)


# Two made-up counties. County 0 carries Harju's name, as in the real map.
COUNTIES = {0: "HARJUMAA", 1: "MADE-UP COUNTY"}


def prepare_gold(spark: SparkSession, names: Names) -> None:
    """Create what the gold tests start from: empty silver for the three sources gold reads,
    the quarantine, the gold tables, an empty predictions table, and the dimensions.
    """
    for source in (TRAIN, ELECTRICITY_PRICES, GAS_PRICES):
        create_silver(spark, source, names.table(source.silver))
    create_quarantine(spark, names.table(QUARANTINE))
    create_gold(spark, names, keys=False)
    create_predictions(spark, names)
    write_dimensions(spark, names, COUNTIES)


def train_row(
    n: int, value: float | None, *, county: int = 0, product_type: int = 1, block: int = 1
) -> dict[str, object]:
    """One made-up silver train row: a consumption row of a household at the n-th hour."""
    return {
        "county": county,
        "is_business": 0,
        "product_type": product_type,
        "is_consumption": 1,
        "hour_local": hour(n),
        "target": value,
        BLOCK: block,
        "row_id": n,
        "prediction_unit_id": 0,
        SOURCE_FILE_SHA256: MADE_UP_SHA256,
    }


def price_row(n: int, price: float) -> dict[str, object]:
    """One made-up silver price row whose Estonian hour is the n-th hour."""
    return {
        "forecast_date": hour(n - 1),
        "euros_per_mwh": price,
        "origin_date": hour(n - 25),
        BLOCK: 1,
        "hour_local": hour(n),
        SOURCE_FILE_SHA256: MADE_UP_SHA256,
    }


def gas_row(n: int, low: float) -> dict[str, object]:
    """One made-up silver gas row for the n-th day."""
    return {
        "forecast_date": day(n),
        "lowest_price_per_mwh": low,
        "highest_price_per_mwh": low + 1,
        "origin_date": day(n - 1),
        BLOCK: 1,
        SOURCE_FILE_SHA256: MADE_UP_SHA256,
    }


def replace_rows(spark: SparkSession, table: str, rows: Sequence[Mapping[str, object]]) -> None:
    """Make a table hold exactly these rows: what a silver table holds after its stream."""
    spark.table(table).limit(0).write.insertInto(table, overwrite=True)
    insert(spark, table, rows)
