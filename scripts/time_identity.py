# scripts/time_identity.py
"""SRC-009's gate, stubbed for RED (C.17): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

IDENTITY = "contracts/time-identity.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
