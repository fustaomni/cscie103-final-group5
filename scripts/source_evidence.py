# scripts/source_evidence.py
"""SRC-010's gate, stubbed for RED (C.18): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

CHAIN = "contracts/source-evidence.toml"
EVIDENCE = "docs/evidence/sources.csv"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
