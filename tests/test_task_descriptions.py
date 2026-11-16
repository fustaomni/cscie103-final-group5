# tests/test_task_descriptions.py
"""A task's description says what the task does, never a rewrite the hub refuses (D.501).

tasks:list shows each description to whoever chooses a task, so a description is a claim. D.298
made worktree:refresh merge origin/develop, and its description went on saying it rebases. A
description that opens with a rewriting verb promises an operation the lineage rules refuse.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REWRITE = re.compile(r"^(Rebase|Amend|Reset|Cherry-pick|Force)\b")


def _descriptions() -> dict[str, str]:
    """Each task mise.toml declares, with its description."""
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    return {
        name: str(task.get("description", ""))
        for name, task in tasks.items()
        if isinstance(task, dict)
    }


def test_no_task_description_promises_a_rewrite() -> None:
    found = _descriptions()
    assert found, "mise.toml declares no task"
    promised = sorted(name for name, text in found.items() if REWRITE.match(text))
    assert promised == [], promised


def test_worktree_refresh_says_it_merges() -> None:
    text = _descriptions()["worktree:refresh"]
    assert text.startswith("Merge"), text
