# tests/test_replay.py
"""The replay harness feeds Enefit one business day per run (F.2).

The daily job admits what has landed. In replay, the harness lands the next business day's
block before each run, so a run sees exactly one new day and a rerun after the last lands
nothing new.
"""

from __future__ import annotations

from nonvacuous import nonempty
from prosumers_pipeline.bronze.replay import ReplayState, replay_once

AVAILABLE = (0, 1, 2)


def test_the_harness_replays_one_business_day_per_run() -> None:
    """F.2: each run lands the next unreplayed business day, and only that one."""
    state = ReplayState(available=AVAILABLE, landed=())
    for day in nonempty(AVAILABLE):
        state = replay_once(state)
        assert state.landed == AVAILABLE[: day + 1]
    assert replay_once(state) == state
