# scripts/storage_layout.py
"""ING-007's gate, stubbed for RED (B.24): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

LAYOUT = "contracts/storage-layout.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
