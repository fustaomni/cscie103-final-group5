# tests/test_sibling_setup.py
"""sibling:setup sets a declared sibling's existing clone up by its own setup task (D.479).

sibling:checkout sets up only a sibling it gives a FAS mode, and sibling:run reaches a sibling
through its gateway, which needs the environment setup creates. So a clone made only to be
measured had no governed way to become workable. This runs the sibling's own setup outside its
gateway, in the environment set_up cleans; the register and location are replaced here.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import sibling_checkout

ENVIRON = {"PATH": "/usr/bin", "VIRTUAL_ENV": "/elsewhere/.venv"}


def _declare(monkeypatch: pytest.MonkeyPatch, clone: Path) -> None:
    monkeypatch.setattr(sibling_checkout, "declared", lambda: (SimpleNamespace(name="recsys"),))
    monkeypatch.setattr(sibling_checkout, "_siblings_parent", lambda: clone.parent)
    monkeypatch.setattr(sibling_checkout, "located", lambda sibling, parent: clone)


def _subject() -> ModuleType:
    module = importlib.import_module("sibling_checkout")
    assert hasattr(module, "_setup_main"), "sibling_checkout has no _setup_main"
    return module


def test_a_declared_siblings_clone_is_set_up_by_its_own_setup_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.479: mise run setup runs in the clone, outside its gateway, VIRTUAL_ENV cleaned."""
    _declare(monkeypatch, tmp_path)
    calls: list[tuple[list[str], Path, dict[str, str]]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append((command, cwd, env))
        return 0

    assert _subject()._setup_main(["recsys"], run=run, environ=ENVIRON) == 0
    assert [(command, cwd) for command, cwd, _ in calls] == [(["mise", "run", "setup"], tmp_path)]
    assert "VIRTUAL_ENV" not in calls[0][2], calls


def test_an_undeclared_sibling_is_not_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.479: a name the register does not declare runs nothing."""
    _declare(monkeypatch, tmp_path)
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    assert _subject()._setup_main(["other"], run=run, environ=ENVIRON) != 0
    assert calls == []


def test_a_sibling_with_no_clone_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.479: a declared sibling whose clone is absent is refused; nothing is cloned here."""
    _declare(monkeypatch, tmp_path / "absent")
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    assert _subject()._setup_main(["recsys"], run=run, environ=ENVIRON) != 0
    assert calls == []


def test_a_failing_setup_is_refused_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.479: a setup that fails is a typed refusal, the clone left as it is."""
    _declare(monkeypatch, tmp_path)

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        return 1

    assert _subject()._setup_main(["recsys"], run=run, environ=ENVIRON) != 0
