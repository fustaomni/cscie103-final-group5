# src/prosumers_pipeline/silver/delta_stream.py
"""Silver: the stream from a bronze table to its typed table, one row per business key (B.4).

Each batch is cast, judged against the source's rules, resolved to one decision per key and
merged. A row that breaks a rule goes to silver_quarantine with the rule's name (B.7).

One decision per key. The batch's rows of the key's highest block are compared with the
key's state: the row silver holds, or the block at which quarantine holds the key in
conflict. A lower block than the state is ignored. A higher block wins when its rows agree
and is a conflict when they differ. The same block is a duplicate when the value agrees and
a conflict when it differs (same_block_conflict, PDF p.6). NULL counts as a value.

The quarantine append carries the id of the stream that owns the checkpoint and the batch
number, so a batch replayed after a failure is appended once. The MERGE is safe to repeat
because it is decided from the state.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from functools import reduce
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import Column as SparkColumn
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as fn

from prosumers_pipeline.checkpoints import (
    RebuildNeededError,
    bind_table,
    is_new,
    recorded_table,
    table_id,
)
from prosumers_pipeline.sources import (
    BLOCK,
    CORRUPT,
    KEY_NOT_READABLE,
    MALFORMED_ROW,
    SAME_BLOCK_CONFLICT,
    SOURCE_FILE,
    SOURCE_FILE_SHA256,
    Source,
)

QUARANTINE_COLUMNS = (
    "source",
    "rule",
    "business_key",
    BLOCK,
    "record",
    "raw_record",
    CORRUPT,
    SOURCE_FILE,
    SOURCE_FILE_SHA256,
)
Hook = Callable[[], None]
# A soft limit on what one batch reads from bronze, so the first load of a large source is
# processed in several batches. The rows silver holds do not depend on how the rows are split.
MAX_BYTES_PER_BATCH = "128m"


def create_silver(spark: SparkSession, source: Source, table: str) -> None:
    """Create the source's silver table when it is missing, with its backstop constraints.

    The key columns and the block are NOT NULL, and each CHECK of the source is added. The
    stream never trips them, because it routes a failing row to quarantine first. They exist
    so that a write that skips the stream and breaks one of them fails (B.7).
    """
    required = (*source.key, BLOCK)
    columns = [
        f"`{one.name}` {one.type}{' NOT NULL' if one.name in required else ''}"
        for one in source.columns
    ]
    columns.append(f"`{SOURCE_FILE_SHA256}` STRING")
    if spark.catalog.tableExists(table):
        return
    spark.sql(f"CREATE TABLE {table} ({', '.join(columns)}) USING DELTA")
    for name, condition in source.checks:
        spark.sql(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition})")


def create_quarantine(spark: SparkSession, table: str) -> None:
    """Create silver_quarantine when it is missing: one layout for the seven sources."""
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {table} (`source` STRING, `rule` STRING, "
        f"`business_key` STRING, `{BLOCK}` INT, `record` STRING, `raw_record` STRING, "
        f"`{CORRUPT}` STRING, `{SOURCE_FILE}` STRING, `{SOURCE_FILE_SHA256}` STRING, "
        "`quarantined_at` TIMESTAMP) USING DELTA"
    )


def _plain(source: Source, name: str) -> SparkColumn:
    """A column as it is compared: zero is added to a DOUBLE, so 0.0 and -0.0 are one value."""
    types = {one.name: one.type for one in source.columns}
    column = fn.col(f"`{name}`")
    return (column + fn.lit(0.0) if types.get(name) == "DOUBLE" else column).alias(name)


def _key_json(source: Source) -> SparkColumn:
    """The business key as one JSON text, the same for a batch row and a silver row."""
    return fn.to_json(fn.struct(*[_plain(source, name) for name in source.key]))


def _signature(source: Source) -> SparkColumn:
    """The compared values as one JSON text, equal exactly when the typed values are equal.

    A NULL value is left out of the JSON, so NULL equals NULL and differs from every value,
    the text NULL included. Zero is added to a DOUBLE, so 0.0 and -0.0 are one value.
    """
    parts = [_plain(source, name) for name in source.values]
    return fn.to_json(fn.struct(*parts)) if parts else fn.lit("")


def _record(source: Source) -> SparkColumn:
    """The typed columns of a row as one JSON text."""
    return fn.to_json(fn.struct(*[fn.col(f"`{one.name}`") for one in source.columns]))


def _typed(source: Source, batch: DataFrame) -> DataFrame:
    """The batch with every silver column cast, its rule if it breaks one, and its key."""
    raw = fn.struct(*[fn.col(f"`{name}`") for name in source.header]).alias("raw")
    typed = batch.select(raw, CORRUPT, SOURCE_FILE, SOURCE_FILE_SHA256).select(
        *[fn.expr(one.expr).alias(one.name) for one in source.columns],
        "raw",
        CORRUPT,
        SOURCE_FILE,
        SOURCE_FILE_SHA256,
    )
    key_missing = fn.lit(False)
    for name in (*source.key, BLOCK):
        key_missing = key_missing | fn.col(f"`{name}`").isNull()
    rule = fn.when(fn.col(CORRUPT).isNotNull(), MALFORMED_ROW).when(key_missing, KEY_NOT_READABLE)
    for one in source.rules:
        rule = rule.when(fn.expr(one.breaks), one.name)
    # A row that breaks a rule keeps its typed columns and its text, each as one JSON value.
    # A good row keeps neither: its typed columns are the row, and its text stays in bronze.
    is_broken = fn.col("rule").isNotNull()
    return (
        typed.withColumn("rule", rule)
        .withColumn("business_key", _key_json(source))
        .withColumn("signature", _signature(source))
        .withColumn("record", fn.when(is_broken, _record(source)))
        .withColumn("raw_record", fn.when(is_broken, fn.to_json("raw")))
        .drop("raw")
    )


def _decide(source: Source, good: DataFrame, silver: DataFrame, quarantine: DataFrame) -> DataFrame:
    """Each row of a key's highest block in the batch, with the action its key takes."""
    by_key = Window.partitionBy(*[fn.col(f"`{name}`") for name in source.key])
    top = (
        good.withColumn("top_block", fn.max(BLOCK).over(by_key))
        .filter(fn.col(BLOCK) == fn.col("top_block"))
        .withColumn("values_seen", fn.size(fn.collect_set("signature").over(by_key)))
    )
    held = silver.select(
        _key_json(source).alias("held_key"),
        fn.col(BLOCK).alias("silver_block"),
        _signature(source).alias("silver_signature"),
    )
    marked = (
        quarantine.filter(
            (fn.col("source") == source.name) & (fn.col("rule") == SAME_BLOCK_CONFLICT)
        )
        .groupBy(fn.col("business_key").alias("marked_key"))
        .agg(fn.max(BLOCK).alias("conflict_block"))
    )
    state = top.join(held, top["business_key"] == held["held_key"], "left").join(
        marked, top["business_key"] == marked["marked_key"], "left"
    )
    in_silver = fn.col("silver_block").isNotNull()
    # The state of a key is the row silver holds; without one, the block it is in conflict at.
    known = fn.coalesce(fn.col("silver_block"), fn.col("conflict_block"))
    higher = known.isNull() | (fn.col("top_block") > known)
    agrees = (fn.col("values_seen") == 1) & fn.col("signature").eqNullSafe(
        fn.col("silver_signature")
    )
    action = (
        fn.when(known.isNotNull() & (fn.col("top_block") < known), "ignore")
        .when(higher & (fn.col("values_seen") == 1), "win")
        .when(higher, "conflict_above")
        .when(in_silver & agrees, "ignore")
        .when(in_silver, "conflict_with_silver")
        .otherwise("conflict_marked")
    )
    return state.withColumn("in_silver", in_silver).withColumn("action", action)


DIRECT = "direct"


def stream_generation(checkpoint: str) -> str:
    """The identity of the stream that owns a checkpoint, read from the checkpoint itself.

    Spark writes it once, when the checkpoint is created, and keeps it for every restart. A
    checkpoint that is removed and created again gets a new one. The quarantine append names
    it, so the batch numbers of a rebuilt stream are not taken for those of the stream before:
    Delta skips an append only when the same stream has already committed that batch.
    """
    return str(json.loads(Path(checkpoint, "metadata").read_text(encoding="utf-8"))["id"])


def batch_writer(
    source: Source,
    silver: str,
    quarantine: str,
    *,
    checkpoint: str | None = None,
    after_quarantine: Hook | None = None,
    after_merge: Hook | None = None,
) -> Callable[[DataFrame, int], None]:
    """The function the silver stream calls for each batch of new bronze rows.

    checkpoint is the stream's checkpoint folder. A caller that is not a stream passes none
    and must give every call on one quarantine table its own batch number.
    The two hooks exist for the replay tests: each is called at the point its name says, and
    a hook that raises is a failure at that point.
    """
    silver_columns = [*[one.name for one in source.columns], SOURCE_FILE_SHA256]
    kept = [name for name in silver_columns if name not in source.key]
    on_key = " AND ".join(f"t.`{name}` = b.`{name}`" for name in source.key)

    def write(batch: DataFrame, batch_id: int) -> None:
        spark = batch.sparkSession
        generation = DIRECT if checkpoint is None else stream_generation(checkpoint)
        app_id = f"silver-{source.name}-{generation}-quarantine"
        # The typed rows and the decisions are each computed once and cut from the plan that
        # made them. The quarantine append and the MERGE then act on the same decisions,
        # whatever the first of them writes. And no later step plans the casts and the rules
        # again: with them in the plan, Spark's optimizer ran out of memory on a source as
        # wide as forecast_weather, as soon as a filter or a join was planned on top of them.
        tagged = _typed(source, batch).localCheckpoint()
        broken = tagged.filter(fn.col("rule").isNotNull())
        good = tagged.filter(fn.col("rule").isNull())
        decided = _decide(
            source, good, spark.table(silver), spark.table(quarantine)
        ).localCheckpoint()
        # A conflicting row is a valid row: it is kept with its typed columns, without text.
        conflicts = (
            decided.filter(fn.col("action").startswith("conflict"))
            .withColumn("rule", fn.lit(SAME_BLOCK_CONFLICT))
            .withColumn("record", _record(source))
        )
        # The silver row that a row of the same block contradicts is quarantined with it.
        contradicted = decided.filter(fn.col("action") == "conflict_with_silver")
        moved = (
            spark.table(silver)
            .withColumn("business_key", _key_json(source))
            .join(contradicted.select("business_key").distinct(), "business_key", "left_semi")
            .withColumn("rule", fn.lit(SAME_BLOCK_CONFLICT))
            .withColumn("record", _record(source))
            .withColumn("raw_record", fn.lit(None).cast("string"))
            .withColumn(CORRUPT, fn.lit(None).cast("string"))
            .withColumn(SOURCE_FILE, fn.lit(None).cast("string"))
        )
        refused = [broken, conflicts, moved]
        rejected = reduce(
            DataFrame.unionByName,
            [
                one.withColumn("source", fn.lit(source.name)).select(*QUARANTINE_COLUMNS)
                for one in refused
            ],
        )
        (
            rejected.withColumn("quarantined_at", fn.current_timestamp())
            .write.format("delta")
            .mode("append")
            .option("txnAppId", app_id)
            .option("txnVersion", batch_id)
            .saveAsTable(quarantine)
        )
        if after_quarantine is not None:
            after_quarantine()
        winners = (
            decided.filter(fn.col("action") == "win")
            .dropDuplicates(list(source.key))
            .select(*[fn.col(f"`{name}`") for name in silver_columns], fn.lit("U").alias("op"))
        )
        types = {one.name: one.type for one in source.columns} | {SOURCE_FILE_SHA256: "STRING"}
        removed = (
            decided.filter(
                fn.col("in_silver")
                & fn.col("action").isin("conflict_above", "conflict_with_silver")
            )
            .select(*[fn.col(f"`{name}`") for name in source.key])
            .distinct()
            .select(
                *[
                    fn.col(f"`{name}`")
                    if name in source.key
                    else fn.lit(None).cast(types[name]).alias(name)
                    for name in silver_columns
                ],
                fn.lit("D").alias("op"),
            )
        )
        (
            DeltaTable.forName(spark, silver)
            .alias("t")
            .merge(winners.unionByName(removed).alias("b"), on_key)
            .whenMatchedDelete(condition="b.op = 'D'")
            .whenMatchedUpdate(
                condition=f"b.op = 'U' AND b.`{BLOCK}` > t.`{BLOCK}`",
                set={name: f"b.`{name}`" for name in kept},
            )
            .whenNotMatchedInsert(
                condition="b.op = 'U'",
                values={name: f"b.`{name}`" for name in silver_columns},
            )
            .execute()
        )
        if after_merge is not None:
            after_merge()

    return write


def reset_silver(
    spark: SparkSession,
    source: Source,
    *,
    silver: str,
    quarantine: str,
    checkpoint: str,
    already_removed: bool = False,
) -> None:
    """Empty what the source's silver stream wrote, so its next run reads bronze from the start.

    The three go together: the checkpoint, the silver rows and the source's quarantine rows.
    The checkpoint is removed first, and only when it is the checkpoint of this silver table:
    the folder must exist and must record this table's id. With the tables emptied and their
    own checkpoint kept, the stream would find nothing new and silver would stay empty.

    If a reset died after the removal, the next run of the stream is refused, because the
    checkpoint is new and the tables hold rows. The reset is then finished by calling it
    again with already_removed=True, which empties the tables and requires the folder to be
    gone.

    The tables stay, with their constraints. The rebuilt quarantine follows the new split of
    bronze into batches, so its rows can differ from the old ones as Section 6 of the plan
    describes; the keys in conflict, and their blocks, are the same.
    """
    folder = Path(checkpoint)
    if already_removed:
        if folder.exists():
            raise RebuildNeededError(f"{checkpoint} still exists: nothing was reset")
    else:
        if not folder.is_dir():
            raise RebuildNeededError(
                f"{checkpoint} is not a checkpoint folder: nothing was reset. If a reset died "
                "after removing it, call reset_silver again with already_removed=True"
            )
        if recorded_table(checkpoint) != table_id(spark, silver):
            raise RebuildNeededError(
                f"{checkpoint} is not the checkpoint of {silver}: nothing was reset"
            )
        shutil.rmtree(checkpoint)
    DeltaTable.forName(spark, silver).delete()
    DeltaTable.forName(spark, quarantine).delete(fn.col("source") == source.name)


def run_silver_stream(
    spark: SparkSession,
    source: Source,
    *,
    bronze: str,
    silver: str,
    quarantine: str,
    checkpoint: str,
    after_quarantine: Hook | None = None,
    after_merge: Hook | None = None,
) -> None:
    """Move every new bronze row of the source into silver or quarantine, then stop.

    trigger(availableNow=True) is the successor of trigger once: the stream processes what
    the checkpoint has not yet recorded and ends.

    A new checkpoint reads bronze from its start. If silver or quarantine still held the
    rows of an earlier checkpoint, quarantine would hold them twice, so the run is refused:
    reset_silver empties the three together.
    """
    create_silver(spark, source, silver)
    create_quarantine(spark, quarantine)
    if is_new(checkpoint):
        refused = spark.table(quarantine).filter(fn.col("source") == source.name)
        if spark.table(silver).limit(1).count() or refused.limit(1).count():
            raise RebuildNeededError(
                f"{checkpoint} is new, and {silver} or the {source.name} rows of quarantine are "
                "not empty: rebuild the three together (reset_silver)"
            )
    bind_table(spark, checkpoint, silver)
    writer = batch_writer(
        source,
        silver,
        quarantine,
        checkpoint=checkpoint,
        after_quarantine=after_quarantine,
        after_merge=after_merge,
    )
    (
        spark.readStream.option("maxBytesPerTrigger", MAX_BYTES_PER_BATCH)
        .table(bronze)
        .writeStream.foreachBatch(writer)
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
