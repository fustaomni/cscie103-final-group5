# src/prosumers_pipeline/bronze/replay.py
"""The replay harness: one Enefit business day lands before each daily run (F.2).

ReplayState is internal and used once, so it is a frozen dataclass rather than a contract; it
becomes a contract the day it is read back from storage, which is a trust boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class ReplayState:
    """The business days the source holds, in order, and those already landed."""

    available: tuple[int, ...]
    landed: tuple[int, ...]


def replay_once(state: ReplayState) -> ReplayState:
    """Land the next business day not yet landed; after the last, land nothing."""
    pending = [day for day in state.available if day not in state.landed]
    if not pending:
        return state
    return replace(state, landed=(*state.landed, pending[0]))
