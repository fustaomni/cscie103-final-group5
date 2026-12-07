# src/prosumers_pipeline/bronze/states.py
"""Ingestion states hold (B.14): file identity, record identity and one disposition per record.

A file is its content: identical bytes staged at two paths are one payload, and the second path
is an alias of it (ING-001). A record is its source, content SHA-256 and source row number, so
identical rows stay two records (ING-004). Each record has exactly one current disposition, by
the precedence QUARANTINED > CONFLICTED > DUPLICATE > SUPERSEDED > ACCEPTED_CURRENT; a record
breaking a rule never takes part in duplicate or conflict detection, and the distinct record ids
equal the sum over dispositions (SLV-003, contracts/record-dispositions.toml).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

RecordId = tuple[str, str, int]
Key = tuple[object, ...]
QUARANTINED = "QUARANTINED"
CONFLICTED = "CONFLICTED"
DUPLICATE = "DUPLICATE"
SUPERSEDED = "SUPERSEDED"
ACCEPTED_CURRENT = "ACCEPTED_CURRENT"


@dataclass(frozen=True)
class FileStates:
    """Payloads by content SHA-256, each with its first path, and every other path as an alias."""

    payloads: dict[str, str] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)


def identify(files: Sequence[tuple[str, bytes]]) -> FileStates:
    """Content-addressed file identity: the same bytes at a second path are an alias."""
    return identify_digests([(path, hashlib.sha256(data).hexdigest()) for path, data in files])


def identify_digests(files: Sequence[tuple[str, str]]) -> FileStates:
    """File identity from each path's SHA-256: a digest seen at a second path is an alias."""
    states = FileStates()
    for path, sha in files:
        if sha in states.payloads:
            states.aliases[path] = sha
            continue
        states.payloads[sha] = path
    return states


@dataclass(frozen=True)
class Record:
    """One physical bronze record, with the fields its disposition is decided from."""

    source: str
    content_sha256: str
    source_row_number: int
    business_key: Key
    data_block_id: int
    values: tuple[tuple[str, object], ...]
    passes_rules: bool

    @property
    def record_id(self) -> RecordId:
        return (self.source, self.content_sha256, self.source_row_number)


def _disposition(
    record: Record, latest: Mapping[Key, int], peers_of: Mapping[tuple[Key, int], list[Record]]
) -> str:
    if not record.passes_rules:
        return QUARANTINED
    peers = peers_of[(record.business_key, record.data_block_id)]
    if len({peer.values for peer in peers}) > 1:
        return CONFLICTED
    if record.record_id != min(peer.record_id for peer in peers):
        return DUPLICATE
    if record.data_block_id < latest[record.business_key]:
        return SUPERSEDED
    return ACCEPTED_CURRENT


def dispositions(records: Sequence[Record]) -> dict[RecordId, str]:
    """Each bronze record's one current disposition; a record id seen twice is refused."""
    ids = [record.record_id for record in records]
    if len(set(ids)) != len(ids):
        raise ValueError("a record id appears twice in bronze, so its disposition is not one")
    latest: dict[Key, int] = {}
    peers_of: dict[tuple[Key, int], list[Record]] = {}
    for record in records:
        if record.passes_rules:
            held = latest.get(record.business_key, record.data_block_id)
            latest[record.business_key] = max(held, record.data_block_id)
            peers_of.setdefault((record.business_key, record.data_block_id), []).append(record)
    return {record.record_id: _disposition(record, latest, peers_of) for record in records}
