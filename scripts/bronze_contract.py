# scripts/bronze_contract.py
"""ING-005's gate, stubbed for RED (B.23): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

BRONZE = "contracts/bronze-contract.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
