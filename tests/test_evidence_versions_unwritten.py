# tests/test_evidence_versions_unwritten.py
"""A first run that wrote nothing sees the table as it stood when the run ended (F.249).

Prod's clean run 662211706668937 re-ran a batch already landed, wrote no version of silver_train,
and release-candidate refused to compose (deploy.yml run 50485703802). These proofs read a
history served from a script: version, timestamp and the job run that wrote each version.
"""

from __future__ import annotations

import json

import pytest

from evidence_compose import QueryFailedError, Rows, _versions

WRITER, RERUN = 600542058243633, 662211706668937


def _commit(version: int, stamp: str, run: int, inserted: int) -> tuple[str | None, ...]:
    job = json.dumps({"jobId": "7", "jobRunId": str(run)})
    metrics = json.dumps({"numOutputRows": str(inserted)})
    return (
        str(version),
        stamp,
        None,
        None,
        "WRITE",
        "{}",
        job,
        None,
        None,
        None,
        None,
        "false",
        metrics,
    )


class _History:
    def __init__(self, rows: Rows) -> None:
        self.history = rows

    def rows(self, statement: str) -> Rows | None:
        return self.history

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        return ()


HISTORY = (
    _commit(2, "2026-12-18T10:00:00.000Z", 1, 5),
    _commit(3, "2026-12-18T22:40:00.000Z", WRITER, 7),
)
WRITER_ENDED = 1_797_634_000_000  # 2026-12-18T22:46:40Z
RERUN_ENDED = 1_797_667_200_000  # 2026-12-19T08:00:00Z


def test_a_rerun_that_wrote_nothing_sees_the_table_as_it_ended() -> None:
    """F.249: the rerun's snapshot is the last version committed before it ended."""
    ran = [RERUN, WRITER]
    snaps = _versions(_History(HISTORY), "t", ran, [RERUN_ENDED, WRITER_ENDED])
    assert snaps[0] == (3, {"inserted": 0, "updated": 0, "deleted": 0})
    assert snaps[1] == (3, {"inserted": 7, "updated": 0, "deleted": 0})


def test_a_version_committed_after_the_run_ended_is_not_its_snapshot() -> None:
    """F.249: a run that ended before every version saw none of them, and is refused."""
    with pytest.raises(QueryFailedError, match="wrote no version"):
        _versions(_History(HISTORY), "t", [RERUN], [1_797_500_000_000])


def test_a_run_with_no_end_time_must_have_written() -> None:
    """F.249: without an end time, a first run that wrote nothing is still refused."""
    with pytest.raises(QueryFailedError, match="wrote no version"):
        _versions(_History(HISTORY), "t", [RERUN])
