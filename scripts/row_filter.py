# scripts/row_filter.py
"""SEC-002's gate, stubbed for RED (D.17): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

FILTER = "contracts/row-filter.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
