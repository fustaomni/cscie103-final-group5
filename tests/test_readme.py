# tests/test_readme.py
"""The README is rendered from its contracts, and a README that drifts from them is refused (A.11).

The team, the timeline and the deck are data; scripts/readme_render.py renders README.md from
them, and this proof compares the committed file with a fresh render, so an edit made to the
README alone, or to a contract without re-rendering, fails the gate.
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
SOURCES = ("team.toml", "timeline.toml", "deck.toml")


def test_the_readme_is_rendered_from_its_contracts() -> None:
    """README.md is exactly what readme_render renders from the three contracts."""
    missing = [name for name in SOURCES if not (ROOT / "contracts" / name).is_file()]
    assert missing == [], missing
    assert importlib.util.find_spec("readme_render") is not None, "scripts/readme_render.py"
    rendered = importlib.import_module("readme_render").render(ROOT)
    assert README.is_file(), README
    assert README.read_text(encoding="utf-8") == rendered
