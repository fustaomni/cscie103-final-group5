# tests/test_silver_stream.py
"""Silver advances incrementally and replays without loss or duplicates (B.4)."""

from __future__ import annotations

import pytest

from prosumers_pipeline.silver.stream import ReplayError, SourceStream, run_available_now

KEY = ("county", "is_business", "product_type", "is_consumption", "hour_local")
HOUR = "2023-05-01 00:00"


def _row(county: int, block: int, target: float) -> dict[str, object]:
    return {
        "county": county,
        "is_business": 0,
        "product_type": 1,
        "is_consumption": 1,
        "hour_local": HOUR,
        "data_block_id": block,
        "target": target,
    }


def _at(county: int) -> tuple[object, ...]:
    return (county, 0, 1, 1, HOUR)


FIRST = (_row(0, 1, 10.0), _row(1, 1, 20.0))
SECOND = (_row(0, 2, 11.0), _row(2, 2, 30.0))
BOTH = (*FIRST, *SECOND)


def test_a_rerun_with_no_new_input_leaves_silver_unchanged() -> None:
    """B.4: a second run over the same bronze takes no rows and changes nothing."""
    stream = SourceStream(key=KEY)
    assert run_available_now(stream, FIRST) == len(FIRST)
    before = dict(stream.silver)
    assert run_available_now(stream, FIRST) == 0
    assert stream.silver == before


def test_a_new_batch_merges_only_its_rows_and_keeps_the_rest() -> None:
    """B.4: only rows past the checkpoint are taken, and earlier silver rows are kept."""
    stream = SourceStream(key=KEY)
    run_available_now(stream, FIRST)
    assert run_available_now(stream, BOTH) == len(SECOND)
    assert stream.silver[_at(0)]["target"] == SECOND[0]["target"]
    assert stream.silver[_at(1)]["target"] == FIRST[1]["target"]
    assert stream.silver[_at(2)]["target"] == SECOND[1]["target"]


def test_a_late_older_block_never_overwrites_a_newer_one() -> None:
    """B.4: a correction from an older data block arriving late does not win."""
    stream = SourceStream(key=KEY)
    run_available_now(stream, (SECOND[0], FIRST[0]))
    assert stream.silver[_at(0)]["data_block_id"] == SECOND[0]["data_block_id"]


def test_a_failure_after_the_merge_replays_without_loss_or_duplicates() -> None:
    """B.4: a batch merged but unchecked is replayed and lands exactly as a clean run."""
    clean = SourceStream(key=KEY)
    run_available_now(clean, FIRST)
    run_available_now(clean, BOTH)
    failed = SourceStream(key=KEY)
    run_available_now(failed, FIRST)
    with pytest.raises(ReplayError):
        run_available_now(failed, BOTH, fail_after_merge=True)
    assert failed.offset == len(FIRST)
    assert run_available_now(failed, BOTH) == len(SECOND)
    assert failed.silver == clean.silver
    assert failed.offset == clean.offset == len(BOTH)
