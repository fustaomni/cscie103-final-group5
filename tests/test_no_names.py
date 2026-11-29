# tests/test_no_names.py
"""No team member's name appears in the repository (A.25): thread titles name roles only.

A thread title's owners, the words in its closing parentheses, may hold only the role ids the
course roles define and the words that join them, so a person's name can never stand there.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = (
    "data-engineer-platform",
    "data-engineer-ingestion",
    "data-architect",
    "bi-analyst",
    "data-scientist-model",
    "data-scientist-scoring",
)
JOINERS = ("backup", "and", "each", "the", "other's", "everyone")


def _strangers(owners: str) -> list[str]:
    words = (word for word in re.split(r"[\s,]+", owners) if word)
    return [word for word in words if word not in ROLES and word not in JOINERS]


def test_every_thread_title_names_roles_only() -> None:
    """A.25: every owned thread title names roles, never a member."""
    plan = tomllib.loads((ROOT / "context" / "plan.toml").read_text(encoding="utf-8"))
    owned = [thread for thread in plan["threads"] if "(" in thread["title"]]
    assert owned, "the plan declares no thread with owners"
    for thread in owned:
        owners = thread["title"].rsplit("(", 1)[1].rstrip(")")
        assert _strangers(owners) == [], (thread["id"], thread["title"])
