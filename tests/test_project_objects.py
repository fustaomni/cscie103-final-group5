# tests/test_project_objects.py
"""The bundle's Unity Catalog objects are named for this project, not the template's (A.6).

A resource key is its identity in bundle state, so it is renamed before the first deploy, when a
rename creates rather than recreates.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field, JsonValue

from contract_base import Reading, from_document
from project_identity import load

ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "resources" / "unity_catalog.yml"


class _Resources(Reading):
    schemas: dict[str, JsonValue] = Field(default_factory=dict)
    volumes: dict[str, JsonValue] = Field(default_factory=dict)


class _Bundle(Reading):
    resources: _Resources


def test_resources_are_named_for_the_project() -> None:
    """The schema and its raw and audit volumes are keyed by the project's schema name."""
    schema = load(ROOT).default_schema
    text = RESOURCES.read_text(encoding="utf-8")
    declared = from_document(_Bundle, yaml.safe_load(text)).resources
    assert set(declared.schemas) == {schema}, declared.schemas
    # F.13 adds the checkpoint volume the incremental streams resume from.
    volumes = {f"{schema}_raw", f"{schema}_audit", f"{schema}_checkpoints"}
    assert set(declared.volumes) == volumes, declared.volumes
    assert "assignment_01" not in text, RESOURCES


def test_the_schema_is_named_for_the_chosen_dataset() -> None:
    """A.9: the team chose Enefit's prosumer data, so the schema is named for it before deploy."""
    assert load(ROOT).default_schema == "prosumers", load(ROOT).default_schema
