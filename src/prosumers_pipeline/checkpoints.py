# src/prosumers_pipeline/checkpoints.py
"""What ties a stream's checkpoint to the table it writes.

A checkpoint records what a stream has already read. It is only right for the table that
stream wrote: a new checkpoint on a table that still holds rows, or an old checkpoint on a
table that was created again, makes a stream skip input or write it twice without an error.
Both streams therefore refuse to start in either case, from the first run that has written
the table's id into the checkpoint folder. A checkpoint made before that record existed is
adopted on its next run, without a comparison. A checkpoint and its table are rebuilt
together.

What the record does not see: rows removed from a table by hand or by RESTORE, which leave
the table's id as it was, and a quarantine table that is created again. reset_silver is the
supported way to rebuild a silver stream.
"""

from __future__ import annotations

import os
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import SparkSession

# The file, inside the checkpoint folder, that holds the id of the table the stream writes.
# Spark reads only its own entries of the folder (metadata, offsets, commits, sources).
TABLE_ID = "_table_id"


class RebuildNeededError(Exception):
    """A checkpoint and the table its stream writes do not belong together."""


def is_new(checkpoint: str) -> bool:
    """True when no stream has yet recorded a batch in the checkpoint folder."""
    offsets = Path(checkpoint, "offsets")
    return not offsets.is_dir() or not any(offsets.iterdir())


def table_id(spark: SparkSession, table: str) -> str:
    """The id Delta gave the table when it was created."""
    row = DeltaTable.forName(spark, table).detail().select("id").first()
    if row is None:
        raise RebuildNeededError(f"{table} has no table id")
    return str(row["id"])


def recorded_table(checkpoint: str) -> str | None:
    """The table id a checkpoint folder records, or None when it records none."""
    marker = Path(checkpoint, TABLE_ID)
    if not marker.is_file():
        return None
    recorded = marker.read_text(encoding="utf-8").strip()
    if not recorded:
        raise RebuildNeededError(f"{marker} is empty: the record of the checkpoint's table is lost")
    return recorded


def bind_table(spark: SparkSession, checkpoint: str, table: str) -> None:
    """Record the table a checkpoint belongs to, or stop if it belongs to another one.

    Delta gives every table an id when it is created, and a table that is dropped and created
    again gets a new one. The id is written into the checkpoint folder on the stream's first
    run and compared on every later run. It is written to a file of its own and moved into
    place, so a run that dies while writing leaves no half-written record.
    """
    current = table_id(spark, table)
    recorded = recorded_table(checkpoint)
    if recorded is None:
        Path(checkpoint).mkdir(parents=True, exist_ok=True)
        fresh = Path(checkpoint, TABLE_ID + ".new")
        fresh.write_text(current, encoding="utf-8")
        os.replace(fresh, Path(checkpoint, TABLE_ID))
    elif recorded != current:
        raise RebuildNeededError(
            f"{checkpoint} records another table than {table} as it is now: the table was "
            "created again while its checkpoint was kept, or the checkpoint is another "
            "stream's. Rebuild the table and its checkpoint together"
        )
