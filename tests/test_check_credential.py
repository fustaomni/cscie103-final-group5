# tests/test_check_credential.py
"""check confirms the Databricks credential before any gate needs it (D.128).

A gate that talks to the workspace declares it; run_check asks for the credential once, before
the first such gate, and starts none of them without it. An offline check runs no such gate, so it
never asks.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import check_all


def test_a_gate_needing_databricks_is_not_started_without_a_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No credential: the gate's command never runs, and the refusal says why."""
    started = tmp_path / "started"
    spec = check_all.GateSpec(
        name="integration",
        command=("touch", str(started)),
        runs_in_hooks=False,
        timeout_seconds=30,
        needs_databricks=True,
    )
    monkeypatch.setattr(check_all, "credential_confirmed", lambda: False)
    assert check_all.run_check(["check"], (spec,)) != 0
    assert not started.exists(), "a gate needing Databricks started without a credential"
    assert "credential" in capsys.readouterr().err


def test_an_offline_check_asks_for_no_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline, a gate needing Databricks still runs and the credential is never asked for."""
    asked: list[bool] = []

    def confirm() -> bool:
        asked.append(True)
        return False

    monkeypatch.setattr(check_all, "credential_confirmed", confirm)
    spec = check_all.GateSpec(
        name="integration",
        command=("true",),
        runs_in_hooks=True,
        timeout_seconds=30,
        needs_databricks=True,
    )
    assert check_all.run_check(["check", "--offline"], (spec,)) == 0
    assert asked == [], asked
