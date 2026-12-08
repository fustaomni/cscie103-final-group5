# tests/test_failure_boundary.py
"""Every governed entrypoint fails through one boundary into a typed, actionable outcome (D.145).

An expected failure is refused as command-outcome/v1 with a stable code; an unexpected one ends
in the last-resort internal_error outcome (D.175); none ends in prose or a bare traceback.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import command_outcome
import repo_history
from command_outcome import CommandOutcome

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _guards(tree: ast.Module) -> list[ast.If]:
    return [
        node
        for node in tree.body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
    ]


def _calls_boundary(guard: ast.If) -> bool:
    for node in ast.walk(guard):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name == "boundary":
                return True
    return False


def test_no_entrypoint_exits_with_prose() -> None:
    bounded: dict[str, bool] = {}
    for path in sorted(SCRIPTS.glob("*.py")):
        guards = _guards(ast.parse(path.read_text(encoding="utf-8")))
        if guards:
            bounded[path.name] = all(_calls_boundary(guard) for guard in guards)
    assert len(bounded) > 0, "no entrypoint was found to judge"
    assert sorted(name for name, ok in bounded.items() if not ok) == []


def test_repo_history_refuses_a_bad_limit_as_data(capsys: pytest.CaptureFixture[str]) -> None:
    code = repo_history.main(["--limit", "0"])
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert (code, outcome.outcome, outcome.code) == (2, "refused", "usage_invalid")
    assert outcome.data["argument"] == "--limit"


def test_an_escaped_exception_ends_in_a_typed_outcome(capsys: pytest.CaptureFixture[str]) -> None:
    def broken() -> int:
        raise RuntimeError("an unforeseen fault")

    code = command_outcome.boundary("probe", broken)
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert (code, outcome.outcome, outcome.code) == (1, "failed", "internal_error")
    cause = outcome.data["cause"]
    assert isinstance(cause, dict)
    assert cause["type"] == "RuntimeError"
