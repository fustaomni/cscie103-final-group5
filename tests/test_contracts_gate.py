# tests/test_contracts_gate.py
"""The contracts gate: each layer's schema is a contract approved before its code (C.1).

ONE DECLARATION. contracts/schemas/layers.toml names, for the silver, gold and predictions
layers, the package that writes the layer and the contract file that holds its schema. The
schema file carries its own status, so the status is stated once.

NO CODE BEFORE ITS CONTRACT. A layer whose schema is not an agreed contract may hold only
functions that refuse to run, so code writing a layer cannot merge before its schema is
approved.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import Literal

from contract_base import Contract, Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
LAYERS = ROOT / "contracts" / "schemas" / "layers.toml"
PACKAGE = ROOT / "src" / "prosumers_pipeline"
GOVERNED = ("gold", "predictions", "silver")


class _Layer(Contract):
    layer: Literal["silver", "gold", "predictions"]
    package: str
    schema_file: str


class _Layers(Contract):
    contract: Literal["layer-schemas/v1"]
    layers: tuple[_Layer, ...]


class _Status(Reading):
    status: Literal["proposed", "agreed"]


def _agreed(schema: Path) -> bool:
    if not schema.is_file():
        return False
    document = tomllib.loads(schema.read_text(encoding="utf-8"))
    return from_document(_Status, document).status == "agreed"


def _refuses(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    body = function.body[1:] if ast.get_docstring(function) else function.body
    return len(body) == 1 and isinstance(body[0], ast.Raise)


def _implemented(package: str) -> list[str]:
    found: list[str] = []
    for module in sorted((PACKAGE / package).rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            functions = (ast.FunctionDef, ast.AsyncFunctionDef)
            if isinstance(node, functions) and not _refuses(node):
                found.append(f"{module.relative_to(ROOT)}:{node.name}")
    return found


def test_every_layer_schema_is_a_contract_approved_before_its_code() -> None:
    """C.1: each layer names its schema; a layer without an agreed schema holds no code."""
    assert LAYERS.is_file(), LAYERS
    document = tomllib.loads(LAYERS.read_text(encoding="utf-8"))
    layers = from_document(_Layers, document).layers
    assert tuple(sorted(one.layer for one in layers)) == GOVERNED, layers
    for one in nonempty(layers):
        assert (PACKAGE / one.package / "__init__.py").is_file(), one.package
        if _agreed(ROOT / one.schema_file):
            continue
        assert _implemented(one.package) == [], (one.layer, _implemented(one.package))
