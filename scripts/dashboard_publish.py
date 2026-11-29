# scripts/dashboard_publish.py
"""BI-003's gate, stubbed for RED (D.27): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

PUBLISH = "contracts/dashboard-publish.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
