# tests/test_no_unmaintained_deps.py
"""F.282: uv.lock holds no package an advisory affects that no release will fix.

bleach is unmaintained since 2026-06-05 and GHSA-g75f-g53v-794x has no fixed version, so no
upgrade clears it. nbconvert, the only package requiring it, leaves the lock with it, and the
notebook:html task nbconvert alone served is retired. No advisory is ignored to get there.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNMAINTAINED = ("bleach",)
CONVERTER = "nbconvert"


def _locked() -> set[str]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {package["name"] for package in lock["package"]}


def test_the_lock_holds_no_unmaintained_bleach() -> None:
    held = sorted(_locked() & {*UNMAINTAINED, CONVERTER})
    assert held == [], held


def test_no_task_runs_the_removed_converter() -> None:
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    running = sorted(name for name, task in tasks.items() if CONVERTER in str(task.get("run", "")))
    assert running == [], running
    assert "notebook:html" not in tasks
