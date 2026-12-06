# tests/test_admission.py
"""B.15: admission and bronze agree on what a staged file holds.

Python admission and the Spark bronze reader each parse the shared fixture; their records must
be identical, value for value, so a row Python admits is the row Spark lands.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from pathlib import Path

import pytest
from lakehouse import session
from pyspark.sql import SparkSession

from prosumers_pipeline.bronze import StagedFile, admit
from prosumers_pipeline.bronze.stream import admit as spark_admit

# THE REPOSITORY KEEPS NO CSV OUTSIDE docs/ (.gitignore), so the staged file is written per run.
ROWS = (
    "county,is_business,product_type,target,is_consumption,datetime,data_block_id",
    "0,0,1,0.713,0,2021-09-01 00:00:00,0",
    "0,0,1,96.590,1,2021-09-01 00:00:00,0",
    "0,0,2,0.000,0,2021-09-01 00:00:00,0",
    "0,0,2,17.314,1,2021-09-01 00:00:00,0",
)
HEADER = tuple(ROWS[0].split(","))
WHEN = datetime(2026, 12, 6, tzinfo=UTC)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    return session()


@pytest.fixture(scope="module")
def staged_csv(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("admission") / "train.csv"
    path.write_text("\n".join(ROWS) + "\n", encoding="utf-8")
    return path


def _from_python(staged_csv: Path) -> list[tuple[str, ...]]:
    with staged_csv.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    staged = StagedFile(path=str(staged_csv), modified_at=WHEN, rows=rows)
    admitted = admit(staged, loaded_at=WHEN)
    return sorted(tuple(row.values[name] for name in HEADER) for row in admitted)


def test_python_and_spark_parse_the_fixture_to_identical_records(
    spark: SparkSession, staged_csv: Path
) -> None:
    """Every record Python admits is the record Spark reads, and no record is on one side only."""
    landed = spark_admit(spark, str(staged_csv), WHEN).collect()
    from_spark = sorted(tuple(str(row[name]) for name in HEADER) for row in landed)
    from_python = _from_python(staged_csv)
    assert len(from_python) == len(ROWS) - 1
    assert from_python == from_spark, (from_python, from_spark)
