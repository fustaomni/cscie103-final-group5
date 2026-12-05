# tests/test_ingestion_states.py
"""Ingestion states hold: file identity, record identity and one disposition each (B.14)."""

from __future__ import annotations

import hashlib
from collections import Counter

import pytest

from prosumers_pipeline.bronze.states import Record, dispositions, identify

SHA_A = "a" * 64
SHA_B = "b" * 64


def _record(
    sha: str, row: int, key: str, block: int, value: float, *, passes: bool = True
) -> Record:
    return Record(
        source="train.csv",
        content_sha256=sha,
        source_row_number=row,
        business_key=(key,),
        data_block_id=block,
        values=(("target", value),),
        passes_rules=passes,
    )


OLDER = _record(SHA_A, 1, "k1", 1, 1.0)
NEWER = _record(SHA_B, 1, "k1", 2, 2.0)
KEPT = _record(SHA_B, 2, "k2", 2, 3.0)
COPY = _record(SHA_B, 3, "k2", 2, 3.0)
ONE_SIDE = _record(SHA_B, 4, "k3", 2, 4.0)
OTHER_SIDE = _record(SHA_B, 5, "k3", 2, 5.0)
BROKEN = _record(SHA_B, 6, "k3", 2, 6.0, passes=False)
BRONZE = (OLDER, NEWER, KEPT, COPY, ONE_SIDE, OTHER_SIDE, BROKEN)


def test_identical_bytes_at_two_paths_are_one_payload_and_an_alias() -> None:
    """B.14: the same bytes staged twice are one payload; the second path is its alias."""
    data = b"county,target\n0,1.5\n"
    sha = hashlib.sha256(data).hexdigest()
    states = identify((("raw/train.csv", data), ("raw/again/train.csv", data)))
    assert states.payloads == {sha: "raw/train.csv"}
    assert states.aliases == {"raw/again/train.csv": sha}


def test_every_bronze_record_has_exactly_one_current_disposition() -> None:
    """B.14: each record gets one disposition by precedence, and every id is counted once."""
    decided = dispositions(BRONZE)
    assert decided == {
        OLDER.record_id: "SUPERSEDED",
        NEWER.record_id: "ACCEPTED_CURRENT",
        KEPT.record_id: "ACCEPTED_CURRENT",
        COPY.record_id: "DUPLICATE",
        ONE_SIDE.record_id: "CONFLICTED",
        OTHER_SIDE.record_id: "CONFLICTED",
        BROKEN.record_id: "QUARANTINED",
    }
    assert sum(Counter(decided.values()).values()) == len({r.record_id for r in BRONZE})


def test_a_record_id_seen_twice_is_refused() -> None:
    """B.14: two physical records sharing one id would need two dispositions, so it fails."""
    with pytest.raises(ValueError, match="appears twice"):
        dispositions((KEPT, KEPT))
