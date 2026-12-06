# tests/test_deps_floor.py
"""uv.lock holds filelock at or above the release that fixes every advisory against it (F.140).

check:deps refused filelock 4.2.4 on 30 advisories published up to 2026-12-04; the latest is
fixed only in 4.2.12. This reads the committed lock offline, so a relock that falls back below
the fix fails the default run, not only the next advisory scan.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaging.version import Version

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
FLOOR = Version("4.2.12")


def test_filelock_is_locked_at_or_above_its_advisory_fix() -> None:
    """F.140: every filelock the lock resolves is at or above the advisory fix."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = [Version(item["version"]) for item in lock["package"] if item["name"] == "filelock"]
    assert all(version >= FLOOR for version in nonempty(locked)), locked
