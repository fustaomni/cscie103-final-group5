# src/prosumers_pipeline/silver/stream.py
"""Silver advances incrementally from bronze and is safe to replay (B.4).

A micro-batch is delivered at least once: its merge commits before its checkpoint advances, so a
failure between the two replays the same batch. The merge is therefore guarded by version: a row
replaces silver only when its data_block_id is newer than the one held, so a replay finds nothing
newer to apply and leaves silver as it was. Each source keeps its own checkpoint.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

Row = Mapping[str, Any]
Key = tuple[Any, ...]
VERSION = "data_block_id"


class ReplayError(RuntimeError):
    """The batch merged but its checkpoint did not advance; the next run replays it."""


@dataclass
class SourceStream:
    """One source's silver rows by business key, and its own checkpoint offset into bronze."""

    key: tuple[str, ...]
    silver: dict[Key, Row] = field(default_factory=dict)
    offset: int = 0


def _wins(incoming: Row, held: Row | None) -> bool:
    return held is None or incoming[VERSION] > held[VERSION]


def merge(silver: Mapping[Key, Row], batch: Sequence[Row], key: tuple[str, ...]) -> dict[Key, Row]:
    """Silver after the batch: per business key, the highest data_block_id seen wins."""
    merged = dict(silver)
    for row in batch:
        at = tuple(row[name] for name in key)
        if _wins(row, merged.get(at)):
            merged[at] = dict(row)
    return merged


def run_available_now(
    stream: SourceStream, bronze: Sequence[Row], *, fail_after_merge: bool = False
) -> int:
    """Merge every bronze row past the checkpoint, then advance it; the rows taken are returned."""
    batch = tuple(bronze[stream.offset :])
    stream.silver = merge(stream.silver, batch, stream.key)
    if fail_after_merge:
        raise ReplayError(f"{len(batch)} rows merged past offset {stream.offset}, unadvanced")
    stream.offset += len(batch)
    return len(batch)
