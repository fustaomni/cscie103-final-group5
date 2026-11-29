# scripts/retry_recovery.py
"""OPS-004's gate, stubbed for RED (F.35): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

RECOVERY = "contracts/retry-recovery.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
