# tests/test_quality_rules.py
"""Check the quality gates of silver train (B.7).

A row that breaks a rule is quarantined with the rule's name and counted, and the stream
keeps the good rows. A write that skips the stream and breaks a constraint of the silver
table fails: the constraints are the backstop behind the rules.
"""

from __future__ import annotations

from pathlib import Path

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.silver.delta_stream import run_silver_stream
from prosumers_pipeline.sources import CORRUPT, QUARANTINE, SOURCE_FILE_SHA256, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

# One row per rule that is applied to a single row.
BROKEN = {
    "malformed_row": {CORRUPT: "0,0,1,5.0,1"},
    "key_not_readable": {"county": "north"},
    "flag_not_0_or_1": {"is_consumption": "2"},
    "target_not_a_number": {"target": "abc"},
    "negative_target": {"target": "-1.5"},
}


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _direct_insert(spark: SparkSession, names: Names, **changed: object) -> None:
    """Insert one row into silver train without the stream, with some values changed."""
    row = lakehouse.train_row(50, 1.0) | changed
    lakehouse.insert(spark, names.table(TRAIN.silver), [row])


def test_a_bad_row_is_quarantined_by_the_stream_and_a_direct_invalid_insert_fails(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check each rule's quarantine row, the count by rule, and the three backstops."""
    good = lakehouse.sample(TRAIN, 0)
    no_target: dict[str, str | None] = dict(lakehouse.sample(TRAIN, 1)) | {"target": None}
    bad = [lakehouse.sample(TRAIN, 10 + n) | change for n, change in enumerate(BROKEN.values())]
    with lakehouse.schema(spark) as names:
        lakehouse.append_bronze(spark, TRAIN, names.table(TRAIN.bronze), [good, no_target, *bad])
        run_silver_stream(
            spark,
            TRAIN,
            bronze=names.table(TRAIN.bronze),
            silver=names.table(TRAIN.silver),
            quarantine=names.table(QUARANTINE),
            checkpoint=str(tmp_path / "silver_train"),
        )
        # The good row and the row with no target are in silver; no refused row is.
        kept = spark.table(names.table(TRAIN.silver)).select("row_id", "target").collect()
        assert sorted((row[0], row[1]) for row in nonempty(kept)) == [(0, 1.0), (1, None)], kept
        refused = nonempty(spark.table(names.table(QUARANTINE)).collect())
        assert sorted(row["rule"] for row in refused) == sorted(BROKEN), refused
        assert {row["source"] for row in refused} == {TRAIN.name}, refused
        assert {row[SOURCE_FILE_SHA256] for row in refused} == {lakehouse.MADE_UP_SHA256}
        malformed = [row for row in refused if row["rule"] == "malformed_row"]
        assert [row[CORRUPT] for row in nonempty(malformed)] == [BROKEN["malformed_row"][CORRUPT]]
        # The run log counts the refused rows by rule: one of each here.
        counted = spark.table(names.table(QUARANTINE)).groupBy("source", "rule").count().collect()
        assert {row["count"] for row in nonempty(counted)} == {1}, counted

        # A write that skips the stream and breaks a constraint fails, and silver keeps 2 rows.
        with pytest.raises(Exception, match="target_is_not_negative"):
            _direct_insert(spark, names, target=-1.0)
        with pytest.raises(Exception, match="flags_are_0_or_1"):
            _direct_insert(spark, names, is_business=2)
        with pytest.raises(Exception, match="NOT NULL constraint violated"):
            _direct_insert(spark, names, county=None)
        assert spark.table(names.table(TRAIN.silver)).count() == 2
