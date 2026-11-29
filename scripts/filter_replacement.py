# scripts/filter_replacement.py
"""SEC-010's gate, stubbed for RED (D.25): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

REPLACEMENT = "contracts/filter-replacement.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
