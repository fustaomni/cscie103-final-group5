# tests/test_data_robustness.py
"""Check robustness proofs 1 to 4, 7 and 9 of PDF p.8 on the data layers (B.9).

One test runs the proofs in order on train, from bronze through silver into the fact and the
extension, and records the row counts of every layer before and after each proof.
Proof 8, the schema change with a full rerun, is not covered here.
"""

from __future__ import annotations

from pathlib import Path

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.extension import check_totals, merge_extension
from prosumers_pipeline.gold.fact import merge_fact
from prosumers_pipeline.gold.tables import EXTENSION, FACT
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.silver.delta_stream import run_silver_stream
from prosumers_pipeline.sources import QUARANTINE, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

Counts = dict[str, int]


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _run(spark: SparkSession, names: Names, root: Path) -> Counts:
    """Run the silver stream and both gold MERGEs, and count the rows of every layer."""
    run_silver_stream(
        spark,
        TRAIN,
        bronze=names.table(TRAIN.bronze),
        silver=names.table(TRAIN.silver),
        quarantine=names.table(QUARANTINE),
        checkpoint=str(root / "silver_train"),
    )
    fact = merge_fact(spark, names, "run")
    extension = merge_extension(spark, names)
    check_totals(spark, names)
    tables = (TRAIN.bronze, TRAIN.silver, QUARANTINE, FACT, EXTENSION)
    counts = {table: spark.table(names.table(table)).count() for table in tables}
    return (
        counts
        | {"fact_writes": fact.inserted + fact.updated + fact.deleted}
        | {"extension_writes": extension.inserted + extension.updated + extension.deleted}
    )


def _land(spark: SparkSession, names: Names, rows: list[dict[str, str]]) -> None:
    """Append rows to bronze train."""
    lakehouse.append_bronze(spark, TRAIN, names.table(TRAIN.bronze), rows)


def _energy(spark: SparkSession, names: Names) -> list[tuple[str, float]]:
    """The fact's energy per hour."""
    rows = spark.table(names.table(FACT)).orderBy("hour_local").collect()
    return [(str(row["hour_local"]), row["energy_kwh"]) for row in rows]


def test_every_data_layer_proof_holds_with_counts_before_and_after(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check the six proofs, each against the counts recorded before it."""
    day_n = [lakehouse.sample(TRAIN, n, block=1, value=10.0 + n) for n in range(3)]
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _land(spark, names, day_n)
        loaded = _run(spark, names, tmp_path)
        assert (loaded[TRAIN.silver], loaded[FACT], loaded[EXTENSION]) == (3, 3, 3), loaded

        # Proof 1: a rerun of day N changes no count and no row of gold.
        rerun = _run(spark, names, tmp_path)
        assert rerun == loaded | {"fact_writes": 0, "extension_writes": 0}, rerun

        # Proof 7: the gold MERGE twice more is still unchanged.
        assert merge_fact(spark, names, "again").unchanged
        assert merge_extension(spark, names).unchanged

        # Proof 2: day N+1 adds only its rows.
        day_n1 = [lakehouse.sample(TRAIN, 24 + n, block=2, value=20.0 + n) for n in range(2)]
        _land(spark, names, day_n1)
        next_day = _run(spark, names, tmp_path)
        assert next_day[TRAIN.bronze] == loaded[TRAIN.bronze] + 2, next_day
        assert (next_day[TRAIN.silver], next_day[FACT], next_day[EXTENSION]) == (5, 5, 5), next_day
        assert (next_day["fact_writes"], next_day["extension_writes"]) == (2, 2), next_day
        assert _energy(spark, names)[:3] == [(lakehouse.hour(n), 10.0 + n) for n in range(3)]

        # Proof 3: duplicate input rows are dropped on the business key.
        _land(spark, names, [day_n[0], day_n[0], day_n1[1]])
        duplicates = _run(spark, names, tmp_path)
        assert duplicates[TRAIN.bronze] == next_day[TRAIN.bronze] + 3, duplicates
        assert duplicates == next_day | {
            TRAIN.bronze: duplicates[TRAIN.bronze],
            "fact_writes": 0,
            "extension_writes": 0,
        }, duplicates

        # Proof 4: a changed record, arriving at a higher block, updates gold.
        _land(spark, names, [lakehouse.sample(TRAIN, 1, block=3, value=55.0)])
        changed = _run(spark, names, tmp_path)
        assert (changed[TRAIN.silver], changed[FACT]) == (5, 5), changed
        assert (changed["fact_writes"], changed["extension_writes"]) == (1, 1), changed
        assert _energy(spark, names)[1] == (lakehouse.hour(1), 55.0)
        assert changed[QUARANTINE] == 0, changed

    # Proof 9: two simulated corrections give the same silver and gold in both file orders.
    first = lakehouse.sample(TRAIN, 0, block=2, value=31.0)
    second = lakehouse.sample(TRAIN, 0, block=3, value=32.0)
    outcomes = []
    for number, order in enumerate(nonempty(((first, second), (second, first)))):
        with lakehouse.schema(spark) as names:
            lakehouse.prepare_gold(spark, names)
            _land(spark, names, [day_n[0]])
            counts = _run(spark, names, tmp_path / f"order-{number}")
            for correction in order:
                _land(spark, names, [correction])
                counts = _run(spark, names, tmp_path / f"order-{number}")
            silver = spark.table(names.table(TRAIN.silver)).select("target", "data_block_id")
            outcomes.append(
                ([tuple(row) for row in silver.collect()], _energy(spark, names), counts[FACT])
            )
    assert nonempty(outcomes)[0] == ([(32.0, 3)], [(lakehouse.hour(0), 32.0)], 1), outcomes
    assert outcomes[0] == outcomes[1], outcomes
