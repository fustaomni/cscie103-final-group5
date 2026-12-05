# scripts/contracts_gate.py
"""contracts:gate -- no layer holds implemented code before its schema is agreed (C.1).

contracts/schemas/layers.toml names each governed layer, the package that writes it and the
file holding its schema. The observation records every layer's schema status (agreed,
proposed or missing) and the functions its package implements; a function whose body only
raises is a refusing stub, not code. runs.contracts_gate decides.
"""

from __future__ import annotations

import ast
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "contracts:gate"
SUBJECT = "contracts_gate"
POLICY = ROOT / "policies" / "runs" / "contracts_gate"
ENTRYPOINT = "data.runs.contracts_gate.deny"
USAGE = "usage: contracts_gate.main() takes no arguments"
LAYERS = Path("contracts") / "schemas" / "layers.toml"
PACKAGE = Path("src") / "prosumers_pipeline"

Status = Literal["agreed", "proposed", "missing"]


class _Layer(Contract):
    """One governed layer as layers.toml declares it."""

    layer: str = Field(min_length=1)
    package: str = Field(min_length=1)
    schema_file: str = Field(min_length=1)


class _Layers(Contract):
    """contracts/schemas/layers.toml: the governed layers."""

    contract: str = Field(pattern=r"^layer-schemas/v1$")
    layers: tuple[_Layer, ...] = Field(min_length=1)


class _Status(Reading):
    """A schema file's own status line."""

    status: Literal["proposed", "agreed"]


class LayerEvidence(Contract):
    """One governed layer as observed: its schema status and the code its package holds."""

    layer: str
    package: str
    schema_file: str
    status: Status
    implemented: tuple[str, ...]


class ContractsGate(Contract):
    """contracts-gate/v1: every governed layer, its schema status and its implemented code."""

    CONTRACT_ID: ClassVar[str] = "contracts-gate/v1"

    contract: Literal["contracts-gate/v1"] = "contracts-gate/v1"
    layers: tuple[LayerEvidence, ...]


def _status(schema: Path) -> Status:
    """agreed or proposed as the schema file states it, missing when there is no file."""
    if not schema.is_file():
        return "missing"
    text = schema.read_text(encoding="utf-8")
    return from_document(_Status, tomllib.loads(text)).status


def _refuses(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """A body that, past its docstring, only raises: an entry point declared, not built."""
    body = function.body[1:] if ast.get_docstring(function) else function.body
    return len(body) == 1 and isinstance(body[0], ast.Raise)


def _implemented(package: Path) -> tuple[str, ...]:
    """Every function in the package that does more than refuse."""
    found: list[str] = []
    for module in sorted(package.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            functions = (ast.FunctionDef, ast.AsyncFunctionDef)
            if isinstance(node, functions) and not _refuses(node):
                found.append(node.name)
    return tuple(found)


def observe(root: Path) -> ContractsGate:
    """Every governed layer, read before any verdict."""
    text = (root / LAYERS).read_text(encoding="utf-8")
    declared = from_document(_Layers, tomllib.loads(text))
    evidence = tuple(
        LayerEvidence(
            layer=one.layer,
            package=one.package,
            schema_file=one.schema_file,
            status=_status(root / one.schema_file),
            implemented=_implemented(root / PACKAGE / one.package),
        )
        for one in declared.layers
    )
    return ContractsGate(layers=evidence)


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """contracts:gate: observed, judged by runs.contracts_gate, reported in one pass."""
    if list(argv or []):
        rejected = schema_verdict(SUBJECT, ContractsGate, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    # A DECLARATION THAT CANNOT BE READ IS REFUSED ON THE SPINE (F.130), never raised past the
    # gate: absent, not TOML, or failing layer-schemas/v1, it names its path.
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        reason = f"{LAYERS} cannot be validated: {failure}"
        rejected = schema_verdict(SUBJECT, ContractsGate, reason)
        return enforce(announce(COMMAND, decide(rejected), "layers_invalid", reasons(rejected), {}))
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "contracts_gate_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.layers)} governed layer(s), no code ahead of its schema"
    return enforce(announce(COMMAND, decision, "contracts_gated", message, {}))
