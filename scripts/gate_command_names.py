# scripts/gate_command_names.py
"""gate:command-names -- every command-outcome envelope names a task a person can run (F.167).

WHY. An envelope's command is what a reader runs next: a refusal that names a command mise does
not declare sends them guessing. Each module's COMMAND constant is read from its syntax tree,
each declared task from mise.toml, and runs.gate_command_names alone decides which may stand.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "gate:command-names"
SUBJECT = "gate_command_names"
POLICY = ROOT / "policies" / "runs" / "gate_command_names"
ENTRYPOINT = "data.runs.gate_command_names.deny"


class NamedCommand(Contract):
    """One module's envelope command: the COMMAND constant a script announces under."""

    path: str
    command: str


class GateCommandNames(Contract):
    """gate-command-names/v1: every envelope command the scripts name, and every declared task."""

    CONTRACT_ID: ClassVar[str] = "gate-command-names/v1"

    contract: Literal["gate-command-names/v1"] = "gate-command-names/v1"
    named: tuple[NamedCommand, ...]
    declared: tuple[str, ...]


def _gate_scripts(root: Path) -> tuple[str, ...]:
    """Every scripts/*.py a check_all GateSpec runs, in the order the gates are declared."""
    tree = ast.parse((root / "scripts" / "check_all.py").read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != "GateSpec":
            continue
        for keyword in node.keywords:
            if keyword.arg == "command" and isinstance(keyword.value, ast.Tuple):
                found += [
                    part.value
                    for part in keyword.value.elts
                    if isinstance(part, ast.Constant)
                    and isinstance(part.value, str)
                    and part.value.startswith("scripts/")
                    and part.value.endswith(".py")
                ]
    return tuple(dict.fromkeys(found))


def _command(path: Path) -> str | None:
    """The module-level COMMAND a script announces its envelope under, if it declares one."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.Assign):
            continue
        named = any(
            isinstance(target, ast.Name) and target.id == "COMMAND" for target in node.targets
        )
        if named and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node.value.value
    return None


class _Tasks(Reading):
    """mise.toml, in mise's own format: only the names of its tasks are read (D.147)."""

    tasks: dict[str, object]


def observe(root: Path) -> GateCommandNames:
    """Each gate script's envelope command, and every task mise.toml declares."""
    named: list[NamedCommand] = []
    for relative in _gate_scripts(root):
        path = root / relative
        command = _command(path) if path.is_file() else None
        if command is not None:
            named.append(NamedCommand(path=relative, command=command))
    text = (root / "mise.toml").read_text(encoding="utf-8")
    tasks = _Tasks.model_validate(tomllib.loads(text)).tasks
    return GateCommandNames(named=tuple(named), declared=tuple(sorted(tasks)))


def main() -> int:
    """Judge every envelope command against mise.toml's declared tasks, on the spine."""
    observed = observe(ROOT)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "gate_command_names_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.named)} envelope command(s), each a declared mise task"
    return enforce(announce(COMMAND, decision, "gate_command_names", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
