# tests/test_gold_merge.py
"""Check the MERGE that writes fact_energy_hourly (B.8).

The tests fill the three silver tables gold reads by hand and run the MERGE. They read what
each MERGE inserted, updated and deleted from the fact's own history.
"""

from __future__ import annotations

from pathlib import Path

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.fact import (
    DuplicateKeyError,
    MergeCounts,
    county_names,
    last_version,
    merge_fact,
    write_dimensions,
)
from prosumers_pipeline.gold.tables import DIM_COUNTY, DIM_DATE, FACT, GOLD_TABLES, statements
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import BLOCK, ELECTRICITY_PRICES, GAS_PRICES, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _train(spark: SparkSession, names: Names, rows: list[dict[str, object]]) -> None:
    """Make silver train hold exactly these rows."""
    lakehouse.replace_rows(spark, names.table(TRAIN.silver), rows)


def _fact(spark: SparkSession, names: Names) -> list[tuple[object, ...]]:
    """The fact's rows: product type, hour, energy, price, low gas price, block, manifest."""
    rows = spark.table(names.table(FACT)).orderBy("product_type", "hour_local").collect()
    return [
        (
            row["product_type"],
            str(row["hour_local"]),
            row["energy_kwh"],
            row["electricity_price_eur_mwh"],
            row["gas_price_low_eur_mwh"],
            row["max_data_block_id"],
            row["origin_manifest_id"],
        )
        for row in rows
    ]


def _versions(spark: SparkSession, names: Names) -> dict[str, int]:
    """The latest version of each of the three silver tables gold reads, by table name."""
    silver = (TRAIN.silver, ELECTRICITY_PRICES.silver, GAS_PRICES.silver)
    return {table: last_version(spark, names.table(table)) for table in silver}


def test_an_unchanged_rerun_merges_zero_inserts_and_zero_updates(spark: SparkSession) -> None:
    """Check the first MERGE's rows and prices, then that a rerun changes no row."""
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _train(spark, names, [lakehouse.train_row(n, 10.0 + n) for n in range(3)])
        lakehouse.insert(
            spark,
            names.table(ELECTRICITY_PRICES.silver),
            [lakehouse.price_row(1, 41.0), lakehouse.price_row(2, 42.0)],
        )
        # Keep low at 30.0 and override the helper's high of 31.0 with 37.5.
        gas = lakehouse.gas_row(0, 30.0) | {"highest_price_per_mwh": 37.5}
        lakehouse.insert(spark, names.table(GAS_PRICES.silver), [gas])
        assert merge_fact(spark, names, "m1") == MergeCounts(inserted=3, updated=0, deleted=0)
        # Hour 0 has no price row, so the LEFT join keeps the fact row with the price NULL.
        assert _fact(spark, names) == [
            (1, lakehouse.hour(0), 10.0, None, 30.0, 1, "m1"),
            (1, lakehouse.hour(1), 11.0, 41.0, 30.0, 1, "m1"),
            (1, lakehouse.hour(2), 12.0, 42.0, 30.0, 1, "m1"),
        ]
        stored = spark.table(names.table(FACT)).collect()
        flags = {(row["is_business"], row["is_consumption"]) for row in stored}
        assert flags == {(False, True)}, flags
        # The high gas price is stored as well: 37.5 at each of the three hours.
        highs = sorted((str(row["hour_local"]), row["gas_price_high_eur_mwh"]) for row in stored)
        assert highs == [(lakehouse.hour(n), 37.5) for n in range(3)]
        again = merge_fact(spark, names, "m2")
        assert again.unchanged, again
        # A rerun writes no row, so every row keeps the manifest that last wrote it.
        assert {row[-1] for row in nonempty(_fact(spark, names))} == {"m1"}


def test_a_correction_updates_the_total_and_a_retry_changes_nothing(spark: SparkSession) -> None:
    """Check the worked example of PDF p.8 on the fact: A = 100, B = 50, A corrected to 120."""
    record_a = lakehouse.train_row(0, 100.0, product_type=1)
    record_b = lakehouse.train_row(0, 50.0, product_type=3)
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _train(spark, names, [record_a])
        assert merge_fact(spark, names, "m1") == MergeCounts(1, 0, 0)
        _train(spark, names, [record_a, record_b])
        assert merge_fact(spark, names, "m2") == MergeCounts(1, 0, 0)
        # The versions while train holds A = 100 and B = 50, for the last step of this test.
        before_the_correction = _versions(spark, names)
        corrected = record_a | {"target": 120.0, BLOCK: 2}
        _train(spark, names, [corrected, record_b])
        assert merge_fact(spark, names, "m3") == MergeCounts(0, 1, 0)
        assert [(row[0], row[2], row[5], row[6]) for row in nonempty(_fact(spark, names))] == [
            (1, 120.0, 2, "m3"),
            (3, 50.0, 1, "m2"),
        ]
        assert merge_fact(spark, names, "m4").unchanged
        # A higher block that leaves the measures as they were still moves the row's block:
        # the column is the highest block among the rows summed (gold-shapes.toml).
        raised = corrected | {BLOCK: 3}
        _train(spark, names, [raised, record_b])
        assert merge_fact(spark, names, "m5") == MergeCounts(0, 1, 0)
        assert _fact(spark, names)[0][5:] == (3, "m5")
        assert merge_fact(spark, names, "m5 again").unchanged
        # A key silver no longer has leaves the fact.
        _train(spark, names, [raised])
        assert merge_fact(spark, names, "m6") == MergeCounts(0, 0, 1)
        # Two silver rows for one key would be summed into one fact row: the MERGE stops.
        lakehouse.insert(spark, names.table(TRAIN.silver), [raised | {"row_id": 99}])
        with pytest.raises(DuplicateKeyError, match="silver_train"):
            merge_fact(spark, names, "m7")
        # INT-004, the last step of this test: a MERGE by an older version map applies the
        # historical silver inputs to the current fact. Train now holds A = 120 twice, which
        # stopped the MERGE above, and the fact holds A = 120 from m5. The expected result,
        # by the versions from before the correction, is A's energy back at 100 at block 1
        # and B's reinsertion. The test observes one insertion and one update, and checks
        # product type, energy, block and id of the two rows. The map is built here from the
        # tables' histories, not read from a stored manifest.
        assert merge_fact(spark, names, "m8", before_the_correction) == MergeCounts(1, 1, 0)
        assert [(row[0], row[2], row[5], row[6]) for row in nonempty(_fact(spark, names))] == [
            (1, 100.0, 1, "m8"),
            (3, 50.0, 1, "m8"),
        ]


def test_no_merge_target_declares_an_identity_column(spark: SparkSession) -> None:
    """Check that no gold table is defined with an identity or a generated column.

    A MERGE into a table with an identity column cannot be repeated to the same result.
    """
    creates, _ = statements()
    assert len(nonempty(creates)) == len(GOLD_TABLES), creates
    for create in nonempty(creates):
        assert "IDENTITY" not in create.upper(), create
        assert "GENERATED" not in create.upper(), create
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        for table in nonempty(GOLD_TABLES):
            fields = nonempty(spark.table(names.table(table)).schema.fields)
            generated = [field.name for field in fields if "delta.identity" in str(field.metadata)]
            assert generated == [], (table, generated)


def test_the_dimensions_are_written_from_the_county_map_and_the_fact_dates(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check that Harju is flagged by its name in the map, and the dates the fact needs."""
    path = tmp_path / "county_id_to_name_map.json"
    path.write_text('{"0": "MADE-UP COUNTY", "7": "HARJUMAA"}', encoding="utf-8")
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _train(spark, names, [lakehouse.train_row(0, 1.0)])
        merge_fact(spark, names, "m1")
        write_dimensions(spark, names, county_names(str(path)))
        flagged = spark.table(names.table(DIM_COUNTY)).filter("is_harju").collect()
        assert [(row["county"], row["county_name"]) for row in nonempty(flagged)] == [
            (7, "HARJUMAA")
        ]
        dates = sorted(str(row[0]) for row in spark.table(names.table(DIM_DATE)).collect())
        assert dates == [lakehouse.day(0), lakehouse.day(1)], dates
