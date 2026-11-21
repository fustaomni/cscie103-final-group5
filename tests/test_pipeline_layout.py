# tests/test_pipeline_layout.py
"""The pipeline's code is the installed src/prosumers_pipeline package (A.13).

ONE HOME FOR PIPELINE CODE. Each layer of the pipeline is a subpackage, so a job task and a test
import the same module, and a new layer or task adds a module without editing the others.

INSTALLED, AND TESTED FROM THIS TREE. The project is installed editable, so the job's wheel and
the tests build one package; pytest's pythonpath puts this tree's src/ first, so a copy of the
tree, as the snapshot gate makes, tests its own source and never the checkout the editable
install points at.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import json
import tomllib
from pathlib import Path
from urllib.parse import urlparse

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "prosumers_pipeline"
DISTRIBUTION = "cscie103-final-group5"
LAYERS = ("bronze", "silver", "gold", "scoring", "quality")


def test_each_layer_is_an_importable_subpackage() -> None:
    """Every layer imports as prosumers_pipeline.<layer>, from src/ in this checkout."""
    for layer in nonempty(LAYERS):
        module = importlib.import_module(f"{PACKAGE}.{layer}")
        origin = Path(module.__file__ or "").resolve()
        assert origin == ROOT / "src" / PACKAGE / layer / "__init__.py", origin


def test_the_package_is_imported_from_its_installation() -> None:
    """The project is installed editable, from a checkout whose pyproject names this project."""
    installed = importlib.metadata.distribution(DISTRIBUTION)
    origin = json.loads(installed.read_text("direct_url.json") or "{}")
    assert origin.get("dir_info", {}).get("editable") is True, origin
    source = Path(urlparse(origin["url"]).path) / "pyproject.toml"
    declared = tomllib.loads(source.read_text(encoding="utf-8"))["project"]["name"]
    assert declared == DISTRIBUTION, source
