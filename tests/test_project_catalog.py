# tests/test_project_catalog.py
"""The project's data lives in its own catalog, named for the project (A.19).

Unity Catalog grants keep the team out of every other catalog; this proof keeps the project
from pointing at one. The identity's catalog is the project name in catalog form, and its
readers group is named for that catalog, so no identity value borrows another project's.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_identity_names_the_project_catalog() -> None:
    """A.19: the catalog and the reader group derive from the project's own name."""
    text = (ROOT / "contracts" / "project-identity.toml").read_text(encoding="utf-8")
    identity = tomllib.loads(text)
    name = identity["name"]
    assert identity["catalog"] == name.replace("-", "_"), identity["catalog"]
    readers = f"{identity['catalog']}_readers"
    assert identity["reader_group"] == readers, identity["reader_group"]
