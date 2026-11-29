# scripts/material_joins.py
"""SRC-008's gate, stubbed for RED (C.19): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

JOINS = "contracts/material-joins.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
