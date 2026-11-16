# scripts/cli_boundary.py
"""cli_boundary -- one Databricks CLI boundary, and every caller outside it declared (D.454).

ONE BOUNDARY, EVERY EXCEPTION NAMED. databricks_cli.py validates each answer the CLI gives as
a model, or refuses naming the call. A module that builds its own CLI invocation -- a list or
tuple whose first element is "databricks", for a subprocess or for any runner -- bypasses it,
so it is declared in contracts/cli-boundary.toml with its reason, and an undeclared one fails.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import Literal, TypeGuard

from pydantic import Field

from contract_base import Contract, from_document

ROOT = Path(__file__).resolve().parent.parent
REGISTER = Path("contracts") / "cli-boundary.toml"
BOUNDARY = "scripts/databricks_cli.py"


class Caller(Contract):
    """A module that invokes the CLI itself, and why the boundary cannot serve it."""

    module: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class Register(Contract):
    """cli-boundary/v1: every module allowed to invoke the CLI outside the boundary."""

    contract: Literal["cli-boundary/v1"]
    callers: tuple[Caller, ...] = ()


class Invocation(Contract):
    """One CLI invocation a module builds, and the line it is on."""

    module: str
    line: int


def load(root: Path = ROOT) -> Register:
    """The register, validated strictly."""
    text = (root / REGISTER).read_text(encoding="utf-8")
    return from_document(Register, tomllib.loads(text))


def _opens_with_the_cli(node: ast.AST) -> TypeGuard[ast.List | ast.Tuple]:
    """A list or tuple literal whose first element is the string "databricks"."""
    if not isinstance(node, ast.List | ast.Tuple) or not node.elts:
        return False
    first = node.elts[0]
    return isinstance(first, ast.Constant) and first.value == "databricks"


def invocations(module: str, source: str) -> tuple[Invocation, ...]:
    """Each list or tuple literal in source that opens with "databricks", in line order."""
    lines = {node.lineno for node in ast.walk(ast.parse(source)) if _opens_with_the_cli(node)}
    return tuple(Invocation(module=module, line=line) for line in sorted(lines))


def observe(root: Path = ROOT) -> tuple[Invocation, ...]:
    """Every invocation the scripts build outside the boundary, module by module."""
    found: list[Invocation] = []
    for path in sorted((root / "scripts").rglob("*.py")):
        module = path.relative_to(root).as_posix()
        if module != BOUNDARY:
            found.extend(invocations(module, path.read_text(encoding="utf-8")))
    return tuple(found)


def undeclared(found: tuple[Invocation, ...], register: Register) -> tuple[Invocation, ...]:
    """The invocations in a module the register does not declare."""
    declared = {caller.module for caller in register.callers}
    return tuple(each for each in found if each.module not in declared)


def stale(found: tuple[Invocation, ...], register: Register) -> tuple[str, ...]:
    """The declared modules that no longer invoke the CLI."""
    invoking = {each.module for each in found}
    return tuple(caller.module for caller in register.callers if caller.module not in invoking)
