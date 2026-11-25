# src/prosumers_pipeline/bronze/ingest.py
"""Admit one staged source file as bronze rows that carry their lineage (A.15).

Spark reads the staged CSV with its header row as the column names and every source column as
a string: no types are inferred. An empty field is read as a missing value. Three lineage
columns are added to every row: the path of the file the row came from, that file's
modification time, and the time of the load.
"""

from __future__ import annotations

from datetime import datetime

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.functions import col, lit

SOURCE_FILE = "source_file"
SOURCE_FILE_MODIFIED_AT = "source_file_modified_at"
LOADED_AT = "loaded_at"
LINEAGE = (SOURCE_FILE, SOURCE_FILE_MODIFIED_AT, LOADED_AT)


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
