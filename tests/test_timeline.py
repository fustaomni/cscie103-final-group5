# tests/test_timeline.py
"""Every deliverable lands by December eighth, the final presentation (A.11).

contracts/timeline.toml holds each deliverable with its due date; the README renders it, and
this proof refuses a deliverable planned past the final presentation.
"""

from __future__ import annotations

import datetime
import tomllib
from pathlib import Path

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
TIMELINE = ROOT / "contracts" / "timeline.toml"
LAST_DAY = datetime.date(2026, 12, 8)


class _Deliverable(Reading):
    name: str
    due: datetime.date


class _Timeline(Reading):
    deliverables: tuple[_Deliverable, ...] = ()


def test_every_deliverable_lands_by_december_eighth() -> None:
    """At least one deliverable is declared, and none is due after December 8."""
    assert TIMELINE.is_file(), TIMELINE
    document = tomllib.loads(TIMELINE.read_text(encoding="utf-8"))
    timeline = from_document(_Timeline, document)
    late = [one.name for one in nonempty(timeline.deliverables) if one.due > LAST_DAY]
    assert late == [], late
