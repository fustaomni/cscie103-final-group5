# tests/test_silver_delta_stream.py
"""Check the stream from bronze to silver on each of the 7 sources (B.4).

The five stream tests: the first batch is processed; a rerun with no new input adds nothing;
a new source batch adds only its rows; a simulated correction changes silver, and gold where
gold reads the source; a failure after the MERGE replays with no row lost or doubled.

The first four share one run of the story, recorded step by step, so each stream starts once.
The conflict rule (same key, same block, different value) is checked on the batch function
itself, called on made-up batches in three different splits.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import lakehouse
import pytest
from delta.tables import DeltaTable
from pyspark.errors import StreamingQueryException
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.checkpoints import RebuildNeededError
from prosumers_pipeline.gold.fact import MergeCounts, merge_fact
from prosumers_pipeline.gold.tables import FACT, create_gold
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.silver.delta_stream import (
    batch_writer,
    create_quarantine,
    create_silver,
    reset_silver,
    run_silver_stream,
)
from prosumers_pipeline.sources import (
    BLOCK,
    BY_NAME,
    KEY_NOT_READABLE,
    QUARANTINE,
    SAME_BLOCK_CONFLICT,
    SOURCES,
    TRAIN,
    Source,
)

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

Rows = list[tuple[object, ...]]
FIRST_KEYS = 3
CORRECTED_VALUE = 9.0
# The sources gold reads: a correction in one of them must change the fact.
GOLD_SOURCES = ("train", "electricity_prices", "gas_prices")


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _run(spark: SparkSession, names: Names, root: Path, source: Source) -> None:
    """Run the source's silver stream once."""
    run_silver_stream(
        spark,
        source,
        bronze=names.table(source.bronze),
        silver=names.table(source.silver),
        quarantine=names.table(QUARANTINE),
        checkpoint=str(root / source.silver),
    )


def _silver(spark: SparkSession, names: Names, source: Source) -> Rows:
    """Every silver row of the source, in a fixed order."""
    return sorted(
        (tuple(row) for row in spark.table(names.table(source.silver)).collect()), key=repr
    )


def _quarantined(spark: SparkSession, names: Names, source: Source) -> list[str]:
    """The rule of every quarantined row of the source."""
    table = spark.table(names.table(QUARANTINE))
    return sorted(row["rule"] for row in table.filter(table["source"] == source.name).collect())


def _unreadable(source: Source, n: int) -> dict[str, str]:
    """A row of the source whose first key column cannot be read."""
    return lakehouse.sample(source, n) | {source.key[0]: "not-a-value"}


def _has_block(source: Source) -> bool:
    """True when the source file carries a block, so a higher block can correct a row."""
    return BLOCK in source.header


@dataclass(frozen=True)
class _Step:
    """What silver and quarantine held for each source after one step of the story."""

    silver: dict[str, Rows]
    quarantined: dict[str, list[str]]
    versions: dict[str, int]
    fact: Rows


@dataclass(frozen=True)
class _Story:
    """The four steps the first four tests read, and what each correction did to the fact."""

    first: _Step
    rerun: _Step
    new_batch: _Step
    correction: _Step
    fact_after: dict[str, MergeCounts]


def _record(spark: SparkSession, names: Names) -> _Step:
    """Record the state of every source, and the fact gold builds from it."""
    merge_fact(spark, names, "story")
    fact = spark.table(names.table(FACT)).drop("origin_manifest_id")
    return _Step(
        silver={one.name: _silver(spark, names, one) for one in SOURCES},
        quarantined={one.name: _quarantined(spark, names, one) for one in SOURCES},
        versions={
            one.name: DeltaTable.forName(spark, names.table(one.silver)).history().count()
            for one in SOURCES
        },
        fact=sorted((tuple(row) for row in fact.collect()), key=repr),
    )


@pytest.fixture(scope="module")
def story(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Story]:
    """Run the four steps once on all 7 streams, recording the state after each."""
    root = tmp_path_factory.mktemp("checkpoints")
    with lakehouse.schema(spark) as names:
        create_gold(spark, names, keys=False)
        for source in SOURCES:
            rows = [lakehouse.sample(source, n) for n in range(FIRST_KEYS)]
            lakehouse.append_bronze(
                spark, source, names.table(source.bronze), [*rows, _unreadable(source, 7)]
            )
            _run(spark, names, root, source)
        first = _record(spark, names)
        for source in SOURCES:
            _run(spark, names, root, source)
        rerun = _record(spark, names)
        for source in SOURCES:
            added = [lakehouse.sample(source, n) for n in (FIRST_KEYS, FIRST_KEYS + 1)]
            lakehouse.append_bronze(spark, source, names.table(source.bronze), added)
            _run(spark, names, root, source)
        new_batch = _record(spark, names)
        fact_after = {}
        for source in SOURCES:
            # One key arrives again with another value: at a higher block where the file has
            # one. For gas it is day 0, the day the made-up train rows are on.
            key = 0 if source.name == "gas_prices" else 1
            corrected = lakehouse.sample(source, key, block=2, value=CORRECTED_VALUE)
            lakehouse.append_bronze(spark, source, names.table(source.bronze), [corrected])
            _run(spark, names, root, source)
            fact_after[source.name] = merge_fact(spark, names, "story")
        correction = _record(spark, names)
        yield _Story(first, rerun, new_batch, correction, fact_after)


def test_the_first_batch_lands_valid_keys_in_silver_and_refused_rows_in_quarantine(
    story: _Story,
) -> None:
    """Stream test 1: silver holds the batch's valid keys, quarantine its refused row."""
    for source in nonempty(SOURCES):
        assert len(story.first.silver[source.name]) == FIRST_KEYS, source.name
        assert story.first.quarantined[source.name] == [KEY_NOT_READABLE], source.name
    # Equation (1): the Estonian hour of a price is its label plus one hour. In a silver price
    # row the label is the first column and hour_local the fifth.
    prices = nonempty(story.first.silver["electricity_prices"])
    labels = [(row[0], row[4]) for row in prices]
    assert all(
        isinstance(label, datetime) and local == label + timedelta(hours=1)
        for label, local in nonempty(labels)
    ), labels


def test_a_rerun_with_no_new_input_leaves_the_silver_delta_tables_unchanged(story: _Story) -> None:
    """Stream test 2: a rerun changes no row and writes no commit to silver."""
    for source in nonempty(SOURCES):
        assert story.rerun.silver[source.name] == story.first.silver[source.name], source.name
        assert story.rerun.quarantined[source.name] == story.first.quarantined[source.name]
        assert story.rerun.versions[source.name] == story.first.versions[source.name], source.name
    assert nonempty(story.rerun.fact) == nonempty(story.first.fact)


def test_a_new_source_batch_adds_only_its_rows(story: _Story) -> None:
    """Stream test 3: the two new keys are added and every earlier row is as it was."""
    for source in nonempty(SOURCES):
        before, after = story.rerun.silver[source.name], story.new_batch.silver[source.name]
        assert len(after) == FIRST_KEYS + 2, (source.name, after)
        assert [row for row in nonempty(before) if row not in after] == [], source.name
        assert story.new_batch.quarantined[source.name] == [KEY_NOT_READABLE], source.name


def test_a_simulated_correction_changes_silver_and_the_gold_that_reads_it(story: _Story) -> None:
    """Stream test 4: a higher block replaces the key's row, and the fact follows.

    The station map has no block: a second row for a point with another value is a conflict,
    so both rows go to quarantine and silver loses the point.
    """
    for source in nonempty(SOURCES):
        before = story.new_batch.silver[source.name]
        after = story.correction.silver[source.name]
        changed = [row for row in nonempty(before) if row not in after]
        assert len(changed) == 1, (source.name, changed)
        if _has_block(source):
            assert len(after) == len(before), source.name
            assert story.correction.quarantined[source.name] == [KEY_NOT_READABLE], source.name
        else:
            assert len(after) == len(before) - 1, source.name
            assert story.correction.quarantined[source.name] == sorted(
                [KEY_NOT_READABLE, SAME_BLOCK_CONFLICT, SAME_BLOCK_CONFLICT]
            ), source.name
    # Each correction in a source gold reads rewrote fact rows, and no other correction did.
    for source in nonempty(SOURCES):
        counts = story.fact_after[source.name]
        if source.name in GOLD_SOURCES:
            assert (counts.inserted, counts.deleted) == (0, 0), (source.name, counts)
            assert counts.updated > 0, (source.name, counts)
        else:
            assert counts.unchanged, (source.name, counts)
    assert len(story.correction.fact) == len(story.new_batch.fact)


def _conflicting(source: Source) -> list[dict[str, str]]:
    """Two rows of one key and block with different values: a conflict inside the batch."""
    return [lakehouse.sample(source, 8, value=1.0), lakehouse.sample(source, 8, value=2.0)]


@pytest.mark.parametrize("hook", ["after_merge", "after_quarantine"])
def test_a_failure_after_the_delta_merge_replays_without_loss_or_duplicates(
    spark: SparkSession, tmp_path: Path, hook: str
) -> None:
    """Stream test 5, on each of the 7 streams, at both points a batch can fail.

    after_merge: the batch fails after the MERGE commits and before the checkpoint.
    after_quarantine: it fails between the quarantine append and the MERGE.
    The batch holds valid keys, a row that breaks a rule, and a conflict. The replay must leave
    silver with each valid key once and quarantine with each refused row once.
    """

    def fail() -> None:
        raise RuntimeError("INJECTED_FAILURE")

    expected = sorted([KEY_NOT_READABLE, SAME_BLOCK_CONFLICT, SAME_BLOCK_CONFLICT])
    with lakehouse.schema(spark) as names:
        for source in nonempty(SOURCES):
            rows = [lakehouse.sample(source, n) for n in range(FIRST_KEYS)]
            lakehouse.append_bronze(
                spark,
                source,
                names.table(source.bronze),
                [*rows, _unreadable(source, 7), *_conflicting(source)],
            )
            with pytest.raises(StreamingQueryException, match="INJECTED_FAILURE"):
                run_silver_stream(
                    spark,
                    source,
                    bronze=names.table(source.bronze),
                    silver=names.table(source.silver),
                    quarantine=names.table(QUARANTINE),
                    checkpoint=str(tmp_path / source.silver),
                    after_merge=fail if hook == "after_merge" else None,
                    after_quarantine=fail if hook == "after_quarantine" else None,
                )
            committed = len(_silver(spark, names, source))
            assert committed == (FIRST_KEYS if hook == "after_merge" else 0), source.name
            assert _quarantined(spark, names, source) == expected, source.name
            _run(spark, names, tmp_path, source)
            assert len(_silver(spark, names, source)) == FIRST_KEYS, source.name
            assert _quarantined(spark, names, source) == expected, source.name


def test_a_stream_is_rebuilt_with_its_tables_or_not_at_all(
    spark: SparkSession, tmp_path: Path
) -> None:
    """Check the rebuild of one source: its checkpoint, silver and its quarantine rows together.

    A new checkpoint on tables that still hold rows is refused, and so is a reset that names
    no checkpoint folder. After reset_silver the stream reads bronze from its start, and
    quarantine holds the refused rows again, under the same rules: the batch numbers of the
    new checkpoint are not taken for those of the old one. A silver table that is created
    again while its checkpoint is kept is refused too.
    """
    checkpoint = tmp_path / TRAIN.silver
    with lakehouse.schema(spark) as names:
        silver, quarantine = names.table(TRAIN.silver), names.table(QUARANTINE)
        rows = [lakehouse.sample(TRAIN, 0), _unreadable(TRAIN, 7), *_conflicting(TRAIN)]
        lakehouse.append_bronze(spark, TRAIN, names.table(TRAIN.bronze), rows)
        _run(spark, names, tmp_path, TRAIN)
        before = (_silver(spark, names, TRAIN), _quarantined(spark, names, TRAIN))
        assert (len(before[0]), len(before[1])) == (1, 3), before
        with pytest.raises(RebuildNeededError, match="rebuild the three together"):
            run_silver_stream(
                spark,
                TRAIN,
                bronze=names.table(TRAIN.bronze),
                silver=silver,
                quarantine=quarantine,
                checkpoint=str(tmp_path / "another"),
            )
        # A folder that is not there, a folder that records no table, and a folder that
        # records another table are each refused, and nothing is emptied.
        (tmp_path / "empty").mkdir()
        (tmp_path / "other").mkdir()
        (tmp_path / "other" / "_table_id").write_text("another-table", encoding="utf-8")
        for wrong, message in nonempty(
            (
                ("typo", "is not a checkpoint folder"),
                ("empty", "is not the checkpoint of"),
                ("other", "is not the checkpoint of"),
            )
        ):
            with pytest.raises(RebuildNeededError, match=message):
                reset_silver(
                    spark,
                    TRAIN,
                    silver=silver,
                    quarantine=quarantine,
                    checkpoint=str(tmp_path / wrong),
                )
        assert (_silver(spark, names, TRAIN), _quarantined(spark, names, TRAIN)) == before
        reset_silver(spark, TRAIN, silver=silver, quarantine=quarantine, checkpoint=str(checkpoint))
        assert (spark.table(silver).count(), spark.table(quarantine).count()) == (0, 0)
        _run(spark, names, tmp_path, TRAIN)
        assert (_silver(spark, names, TRAIN), _quarantined(spark, names, TRAIN)) == before
        # A reset that died after removing the checkpoint: the run is refused, and the reset
        # is finished with already_removed, which requires the folder to be gone.
        with pytest.raises(RebuildNeededError, match="still exists"):
            reset_silver(
                spark,
                TRAIN,
                silver=silver,
                quarantine=quarantine,
                checkpoint=str(checkpoint),
                already_removed=True,
            )
        shutil.rmtree(checkpoint)
        with pytest.raises(RebuildNeededError, match="rebuild the three together"):
            _run(spark, names, tmp_path, TRAIN)
        reset_silver(
            spark,
            TRAIN,
            silver=silver,
            quarantine=quarantine,
            checkpoint=str(checkpoint),
            already_removed=True,
        )
        _run(spark, names, tmp_path, TRAIN)
        assert (_silver(spark, names, TRAIN), _quarantined(spark, names, TRAIN)) == before
        spark.sql(f"DROP TABLE {silver}")
        with pytest.raises(RebuildNeededError, match="created again"):
            _run(spark, names, tmp_path, TRAIN)


def test_values_are_compared_as_typed_values_and_a_block_must_be_whole(
    spark: SparkSession,
) -> None:
    """Check three points of the cast: zero, a missing value, and the block of the weather file.

    0.0 and -0.0 are one target, so the two rows are a duplicate, and one latitude, so two
    rows that differ elsewhere are a conflict. A missing station name and
    the name written NULL are two values, so the two rows are a conflict. A block that is not
    a whole number that fits INT is not readable.
    """
    weather = BY_NAME["historical_weather"]
    station_map = BY_NAME["weather_station_to_county_mapping"]
    named: dict[str, str | None] = dict(lakehouse.sample(station_map, 0))
    cases: tuple[tuple[Source, Sequence[Mapping[str, str | None]], int, list[str]], ...] = (
        (TRAIN, [_train(0, 1, 0.0), _train(0, 1, -0.0)], 1, []),
        (
            BY_NAME["forecast_weather"],
            [
                dict(lakehouse.sample(BY_NAME["forecast_weather"], 0, value=value))
                | {"latitude": latitude}
                for latitude, value in (("0.0", 1.0), ("-0.0", 2.0))
            ],
            0,
            [SAME_BLOCK_CONFLICT, SAME_BLOCK_CONFLICT],
        ),
        (
            station_map,
            [named | {"county_name": "NULL"}, named | {"county_name": None}],
            0,
            [SAME_BLOCK_CONFLICT, SAME_BLOCK_CONFLICT],
        ),
        (
            weather,
            [
                dict(lakehouse.sample(weather, n)) | {BLOCK: block}
                for n, block in enumerate(("1.0", "1.5", "1.00001", "NaN", "3000000000.0"))
            ],
            1,
            [KEY_NOT_READABLE] * 4,
        ),
    )
    for source, rows, kept, refused in nonempty(cases):
        with lakehouse.schema(spark) as names:
            silver, quarantine = names.table(source.silver), names.table(QUARANTINE)
            create_silver(spark, source, silver)
            create_quarantine(spark, quarantine)
            write = batch_writer(source, silver, quarantine)
            # One row per batch for the weather point: the second row then meets the first
            # in silver, where the key is matched as text.
            one_by_one = source.name == "forecast_weather"
            batches = [[row] for row in rows] if one_by_one else [list(rows)]
            for batch_id, batch in enumerate(nonempty(batches)):
                write(lakehouse.bronze_frame(spark, source, batch), batch_id)
            assert spark.table(silver).count() == kept, source.name
            assert _quarantined(spark, names, source) == refused, source.name


def _train(n: int, block: int, value: float | None) -> dict[str, str | None]:
    """A made-up train row; value None is a missing target."""
    row: dict[str, str | None] = dict(lakehouse.sample(TRAIN, n, block=block))
    row["target"] = None if value is None else str(value)
    return row


# One list of rows whose keys each end in a final state, so the split must not matter.
CONFLICT_ROWS = (
    _train(0, 1, 1.0),
    _train(1, 1, 1.0),
    _train(1, 1, 2.0),
    _train(2, 1, 1.0),
    _train(2, 2, 5.0),
    _train(3, 1, 1.0),
    _train(3, 1, 1.0),
    _train(4, 1, None),
    _train(4, 1, None),
    _train(5, 1, 1.0),
    _train(5, 2, 3.0),
    _train(5, 2, 4.0),
)
SPLITS = (
    (range(12),),
    (range(6), range(6, 12)),
    (range(6, 12), range(6)),
    ((0, 2, 4, 6, 8, 10), (1, 3, 5, 7, 9, 11)),
)


def test_a_same_block_conflict_gives_the_same_silver_whatever_the_batch_split(
    spark: SparkSession,
) -> None:
    """Check the conflict rule of PDF p.6 on the batch function, in four splits of one input.

    Key 1 has two values in one block: neither reaches silver. Key 2 is corrected by block 2.
    Keys 3 and 4 are duplicates, one of them with no target: each is one row. Key 5 conflicts
    in block 2, above its block 1 row: the key leaves silver.
    """
    outcomes = []
    for split in nonempty(SPLITS):
        with lakehouse.schema(spark) as names:
            silver, quarantine = names.table(TRAIN.silver), names.table(QUARANTINE)
            create_silver(spark, TRAIN, silver)
            create_quarantine(spark, quarantine)
            write = batch_writer(TRAIN, silver, quarantine)
            for batch_id, part in enumerate(split):
                frame = lakehouse.bronze_frame(spark, TRAIN, [CONFLICT_ROWS[i] for i in part])
                write(frame, batch_id)
            held = spark.table(silver).select("hour_local", "target", BLOCK).collect()
            outcomes.append(sorted((str(row[0]), row[1], row[2]) for row in held))
            refused = spark.table(quarantine)
            assert {row["rule"] for row in nonempty(refused.collect())} == {SAME_BLOCK_CONFLICT}
    expected = [
        (lakehouse.hour(0), 1.0, 1),
        (lakehouse.hour(2), 5.0, 2),
        (lakehouse.hour(3), 1.0, 1),
        (lakehouse.hour(4), None, 1),
    ]
    assert [one for one in nonempty(outcomes) if one != expected] == [], outcomes


def test_a_conflicted_key_stays_out_until_a_higher_block_arrives(spark: SparkSession) -> None:
    """Check that a later row of the conflicted block is quarantined, and block 2 then wins."""
    with lakehouse.schema(spark) as names:
        silver, quarantine = names.table(TRAIN.silver), names.table(QUARANTINE)
        create_silver(spark, TRAIN, silver)
        create_quarantine(spark, quarantine)
        write = batch_writer(TRAIN, silver, quarantine)
        batches = (
            [_train(1, 1, 1.0)],
            [_train(1, 1, 2.0)],
            [_train(1, 1, 1.0)],
            [_train(1, 2, 7.0)],
        )
        counts = []
        for batch_id, rows in enumerate(nonempty(batches)):
            write(lakehouse.bronze_frame(spark, TRAIN, rows), batch_id)
            counts.append((spark.table(silver).count(), spark.table(quarantine).count()))
        # One row in silver; the conflict moves it out with the row that contradicts it; the
        # third row of block 1 is quarantined too; block 2 then enters silver.
        assert counts == [(1, 0), (0, 2), (0, 3), (1, 3)], counts
        row = nonempty(spark.table(silver).collect())[0]
        assert (row["target"], row[BLOCK]) == (7.0, 2), row
