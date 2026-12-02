# tests/test_src_001_wiring.py
"""The staged-source check is wired, not just written (C.20, SRC-001 RUN)."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_run_first_judges_its_staged_sources() -> None:
    """C.20: bundle:run's first step is the source approval check, on its target."""
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    steps = tasks["bundle:run"]["run"]
    assert isinstance(steps, list) and len(steps) == 3, steps
    assert steps[0].endswith('scripts/source_approval_run.py "${usage_target}"'), steps
