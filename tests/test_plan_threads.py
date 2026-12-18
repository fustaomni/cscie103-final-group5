# tests/test_plan_threads.py
"""The plan declares only threads that hold work (F.242).

A thread is a heading over steps. Once F.126 superseded every step thread G held, the heading
held none, and plan:status printed it as 0/0: work neither open nor done. The superseded
decisions stay as the record and their ids stay reserved; only an empty heading is refused.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "context" / "plan.toml"


def _ids(entries: object, key: str) -> list[str]:
    assert isinstance(entries, list), entries
    return [str(entry[key]) for entry in entries if isinstance(entry, dict)]


def _empty(plan: dict[str, object]) -> list[str]:
    """The threads a plan declares that no step names."""
    used = set(_ids(plan.get("steps", []), "thread"))
    return [one for one in _ids(plan.get("threads", []), "id") if one not in used]


def test_the_committed_plan_declares_no_empty_thread() -> None:
    """F.242: every thread context/plan.toml declares holds at least one step."""
    plan = tomllib.loads(PLAN.read_text(encoding="utf-8"))
    assert nonempty(_ids(plan.get("threads", []), "id")), plan.get("threads")
    assert _empty(plan) == [], _empty(plan)


def test_a_thread_holding_no_step_is_found() -> None:
    """F.242: a declared thread no step names is named, so the committed check can bite."""
    plan: dict[str, object] = {
        "threads": [{"id": "F", "title": "work"}, {"id": "G", "title": "logistics"}],
        "steps": [{"id": "F.1", "thread": "F"}],
    }
    assert _empty(plan) == ["G"], _empty(plan)
