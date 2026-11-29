# scripts/security_rubric.py
"""SEC-007's gate, stubbed for RED (D.22): it refuses everything until GREEN judges."""

from __future__ import annotations

from pathlib import Path

RUBRIC = "contracts/security-rubric.toml"


def main(*, root: Path) -> int:
    """RED stub, fail-closed: nothing is judged yet, so nothing passes."""
    del root
    return 1
