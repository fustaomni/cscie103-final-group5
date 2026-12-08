# tests/test_safe_exec.py
"""One execution helper: a pinned program, a declared environment, a deadline (D.146)."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
ENV = "/usr/bin/env"
SLEEP = "/bin/sleep"


def _helper() -> ModuleType:
    return importlib.import_module("safe_exec")


def test_a_program_not_given_as_an_absolute_path_is_refused() -> None:
    helper = _helper()
    bare = helper.ExecRequest(program="env", arguments=(), deadline_seconds=5.0, environment={})
    pinned = helper.ExecRequest(program=ENV, arguments=(), deadline_seconds=5.0, environment={})
    assert helper.judge(bare).action != "proceed"
    assert helper.judge(pinned).action == "proceed"
    assert helper.run(bare).termination.kind == "launch_failed"


def test_only_the_declared_environment_reaches_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAFE_EXEC_LEAK", "inherited")
    helper = _helper()
    declared = {"SAFE_EXEC_PROBE": "declared"}
    request = helper.ExecRequest(
        program=ENV, arguments=(), deadline_seconds=5.0, environment=declared
    )
    result = helper.run(request)
    assert result.termination.kind == "exited", result
    lines = result.stdout.splitlines()
    assert "SAFE_EXEC_PROBE=declared" in lines
    assert not [line for line in lines if line.startswith(("SAFE_EXEC_LEAK=", "HOME="))]


def test_a_run_past_its_deadline_ends_as_timed_out() -> None:
    helper = _helper()
    with pytest.raises(ValueError, match="deadline_seconds"):
        helper.ExecRequest(program=SLEEP, arguments=("1",), deadline_seconds=0, environment={})
    late = helper.ExecRequest(program=SLEEP, arguments=("5",), deadline_seconds=0.3, environment={})
    assert helper.run(late).termination.kind == "timed_out"


def test_no_new_direct_subprocess_call_passes_the_ratchet(tmp_path: Path) -> None:
    helper = _helper()
    inventory = helper.observe(ROOT)
    over = {
        path: (calls, inventory.baseline.get(path, 0))
        for path, calls in inventory.counts.items()
        if calls > inventory.baseline.get(path, 0)
    }
    assert helper.audit(ROOT).action == "proceed", over
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "spawner.py").write_text(
        "import subprocess\n\nsubprocess.run(['true'], check=False)\n", encoding="utf-8"
    )
    assert helper.audit(tmp_path).action != "proceed"
