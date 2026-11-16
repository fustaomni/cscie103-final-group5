# tests/test_sibling_run.py
"""sibling:run runs a declared sibling's task through its own gateway (D.473).

The sibling records the run in its own ledger; the hub only resolves the declared clone and
hands the task over with the environment set_up uses, so nothing global changes. The register,
the parent and the location are replaced here, so no clone, network or real sibling is touched.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import sibling_checkout

ENVIRON = {"PATH": "/usr/bin"}


def _declare(monkeypatch: pytest.MonkeyPatch, clone: Path) -> None:
    monkeypatch.setattr(sibling_checkout, "declared", lambda: (SimpleNamespace(name="recsys"),))
    monkeypatch.setattr(sibling_checkout, "_siblings_parent", lambda: clone.parent)
    monkeypatch.setattr(sibling_checkout, "located", lambda sibling, parent: clone)


def test_a_declared_siblings_task_runs_through_its_own_gateway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _declare(monkeypatch, tmp_path)
    calls: list[tuple[list[str], Path]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append((command, cwd))
        return 0

    code = sibling_checkout._run_main(["recsys", "status:paths", "--x"], run=run, environ=ENVIRON)
    assert code == 0
    assert calls == [(["mise", "run", "run", "status:paths", "--x"], tmp_path)]


def test_an_undeclared_sibling_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _declare(monkeypatch, tmp_path)
    calls: list[list[str]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
        calls.append(command)
        return 0

    code = sibling_checkout._run_main(["other", "status:paths"], run=run, environ=ENVIRON)
    assert code != 0
    assert calls == []
