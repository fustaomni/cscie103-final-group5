# scripts/dr_reconstruction.py
"""OPS-006's gate, stubbed for RED (F.37): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

RECONSTRUCTION = "contracts/dr-reconstruction.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
