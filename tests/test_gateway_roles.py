# tests/test_gateway_roles.py
"""The gateway's four roles, their import boundaries and their order (D.143)."""

from __future__ import annotations

import ast
import importlib
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

import run_task
from spine import Decision

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
# HIGHEST FIRST: a role may import only the roles after it, never one before it.
ROLES = ("gateway_enforcer", "gateway_evaluator", "gateway_runner", "gateway_recorder")
GATEWAY = ("run_task", *ROLES)


def _imports(module: str) -> list[tuple[str, tuple[str, ...]]]:
    """Each import in a module: the module imported, and the names taken from it."""
    tree = ast.parse((SCRIPTS / f"{module}.py").read_text(encoding="utf-8"))
    found: list[tuple[str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, ()) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found.append((node.module, tuple(alias.name for alias in node.names)))
    return found


def test_each_role_imports_only_the_roles_beneath_it() -> None:
    crossings: dict[str, list[str]] = {}
    for at, role in enumerate(ROLES):
        taken = {name for name, _ in _imports(role) if name in ROLES}
        above = taken - set(ROLES[at + 1 :])
        if above:
            crossings[role] = sorted(above)
    assert crossings == {}


def test_the_evaluator_decides_without_starting_a_process() -> None:
    imported = {name for name, _ in _imports("gateway_evaluator")}
    assert imported.isdisjoint({"subprocess", "gateway_runner"}), sorted(imported)
    evaluator = importlib.import_module("gateway_evaluator")
    refused = evaluator.judge(evaluator.RunRequest(task="probe", declared=False))
    allowed = evaluator.judge(evaluator.RunRequest(task="probe", declared=True))
    assert refused.action != "proceed"
    assert allowed.action == "proceed"


def test_only_the_recorder_appends_to_the_ledger() -> None:
    appenders = sorted(
        module
        for module in GATEWAY
        for name, taken in _imports(module)
        if name == "run_ledger" and "append" in taken
    )
    assert appenders == ["gateway_recorder"]


class _RecordedError(Exception):
    """Raised by the recorder's stand-in, so the gateway stops once all four roles ran."""


def _stand_in(order: list[str], role: str, result: object) -> Callable[..., object]:
    """A role that notes it ran; the recorder's stops the gateway after it."""

    def played(*_: object, **__: object) -> object:
        order.append(role)
        if role == "record":
            raise _RecordedError
        return result

    return played


def test_the_gateway_composes_the_four_roles_in_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    order: list[str] = []
    proceed = cast(Decision, SimpleNamespace(action="proceed", reason_code="ALL_RULES_PASS"))
    monkeypatch.setattr(run_task, "hold", _stand_in(order, "hold", None))
    monkeypatch.setattr(run_task, "judge", _stand_in(order, "judge", proceed))
    ran = run_task.TaskRun(
        task="probe",
        arguments=(),
        exit_code=0,
        duration_seconds=0.0,
        output_lines=0,
        output_sha256="0" * 64,
        tail=(),
    )
    monkeypatch.setattr(run_task, "launch", _stand_in(order, "launch", ran))
    monkeypatch.setattr(run_task, "record", _stand_in(order, "record", None))
    with pytest.raises(_RecordedError):
        run_task.main(
            ["probe"],
            ledger=tmp_path / "runs.jsonl",
            declared=frozenset({"probe"}),
            read_only=frozenset(),
            signer=None,
            toolchain=lambda: proceed,
            identity=lambda: proceed,
        )
    assert order == ["hold", "judge", "launch", "record"]
