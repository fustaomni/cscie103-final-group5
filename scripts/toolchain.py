# scripts/toolchain.py
"""toolchain -- every tool a task runs resolves from the flake (D.542).

contracts/toolchain.toml declares each tool: the binary a task calls, the nixpkgs attribute the
devShell installs it from, the package name its store path carries when that differs, and any
minimum version. The gateway observes what a task would run, as toolchain/v1, and
policies/runs/toolchain decides before every task.

OBSERVED WITHOUT A SUBPROCESS. nix develop exports the devShell's nativeBuildInputs, so its
packages are read from the environment, and each tool's version from its store path's name.
"""

from __future__ import annotations

import os
import re
import shutil
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract, from_document
from spine import Decision, decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = ROOT / "contracts" / "toolchain.toml"
SUBJECT = "toolchain"
POLICY = ROOT / "policies" / "runs" / "toolchain"
ENTRYPOINT = "data.runs.toolchain.deny"
STORE = Path("/nix/store")
NAMED = re.compile(r"^[0-9a-z]{32}-(?P<pname>.+?)-(?P<version>[0-9][^-]*)$")


class Tool(Contract):
    """One declared tool: its binary, its nixpkgs attribute, its store name and its minimum."""

    name: str
    attribute: str
    pname: str = ""
    minimum: str = ""


class Declaration(Contract):
    """toolchain-declaration/v1: contracts/toolchain.toml, every tool a task may run."""

    CONTRACT_ID: ClassVar[str] = "toolchain-declaration/v1"

    contract: Literal["toolchain-declaration/v1"] = "toolchain-declaration/v1"
    tools: tuple[Tool, ...]


class Resolved(Contract):
    """Where one declared tool resolved: its real path, its store path and its version."""

    name: str
    path: str
    store_path: str
    version: str


class Toolchain(Contract):
    """toolchain/v1: what the gateway observed for every declared tool, and the devShell."""

    CONTRACT_ID: ClassVar[str] = "toolchain/v1"

    contract: Literal["toolchain/v1"] = "toolchain/v1"
    shell: Literal["nix", "mise"] = "nix"
    declared: tuple[Tool, ...]
    devshell: tuple[str, ...]
    observed: tuple[Resolved, ...]
    # THE TASK JUDGED (D.600): the repair path is decided from it, never assumed.
    task: str = ""


def store_path(path: str) -> str:
    """The store directory a path lives under, or empty when it is outside /nix/store."""
    parts = Path(path).parts
    depth = len(STORE.parts)
    inside = len(parts) > depth and Path(*parts[:depth]) == STORE
    return str(Path(*parts[: depth + 1])) if inside else ""


def named(store: str) -> tuple[str, str]:
    """A store path's package name and version, read from its name."""
    found = NAMED.match(Path(store).name) if store else None
    return (found["pname"], found["version"]) if found else ("", "")


def declaration(path: Path = DECLARATION) -> Declaration:
    return from_document(Declaration, tomllib.loads(path.read_text(encoding="utf-8")))


def observe(declared: Declaration, environ: Mapping[str, str], task: str = "") -> Toolchain:
    """The devShell's packages, and each declared tool as the task's PATH resolves it."""
    shell: Literal["nix", "mise"] = "nix" if environ.get("IN_NIX_SHELL") else "mise"
    inputs = f"{environ.get('nativeBuildInputs', '')} {environ.get('buildInputs', '')}".split()
    devshell = sorted({named(store_path(entry))[0] for entry in inputs} - {""})
    resolved: list[Resolved] = []
    for tool in declared.tools:
        found = shutil.which(tool.name, path=environ.get("PATH"))
        real = os.path.realpath(found) if found else ""
        store = store_path(real)
        resolved.append(
            Resolved(name=tool.name, path=real, store_path=store, version=named(store)[1])
        )
    return Toolchain(
        shell=shell,
        declared=declared.tools,
        devshell=tuple(devshell),
        observed=tuple(resolved),
        task=task,
    )


def judge(observed: Toolchain) -> Decision:
    """runs.toolchain's decision on what was observed."""
    return decide(evaluate(observed, SUBJECT, POLICY, ENTRYPOINT))


def check(environ: Mapping[str, str] | None = None, *, task: str = "") -> Decision:
    """The gateway's question before every task: does this toolchain come from the flake?"""
    found = os.environ if environ is None else environ
    return judge(observe(declaration(), found, task))
