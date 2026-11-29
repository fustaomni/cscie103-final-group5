# scripts/parser_parity.py
"""ING-009's gate, stubbed for RED (B.22): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

PARITY = "contracts/parser-parity.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
