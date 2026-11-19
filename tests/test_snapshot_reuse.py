# tests/test_snapshot_reuse.py
"""A reused snapshot pass still names every gate it stands for (D.519).

The publication policy reads the snapshot as in-toto's test result: each declared gate must be
listed as passed. A cache hit is reported per task, never as an empty run, so a reused pass lists
each offline gate as reused, and a publication that expects more than that set is gated afresh.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import snapshot_gate
from check_all import GATES, selected

SHA = "a" * 40


def _reusable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(snapshot_gate, "resolve", lambda _root, _rev: SimpleNamespace(hex=SHA))
    monkeypatch.setattr(snapshot_gate, "passed_for_tree", lambda _tree, _ledger: True)


def test_a_reused_snapshot_names_every_gate_it_stands_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.519: each offline gate is listed as reused, so the publication sees every one."""
    _reusable(monkeypatch)
    result = snapshot_gate.gate(tmp_path, check=("true",), ledger=tmp_path / "ledger.jsonl")
    expected = tuple(spec.name for spec in selected(GATES, hooks=True))
    assert result.outcome == "passed", result
    assert tuple(ran.name for ran in result.gates) == expected, result.gates
    assert {ran.state for ran in result.gates} == {"reused"}, result.gates


def test_a_publication_expecting_more_gates_is_not_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.519: a gate beyond the offline set was never recorded, so the snapshot is gated."""
    _reusable(monkeypatch)
    monkeypatch.setattr(snapshot_gate, "add_filled", lambda *_: "not created")
    monkeypatch.setattr(snapshot_gate, "git", lambda *_: None)
    command = snapshot_gate.command_for(("pii",))
    ledger = tmp_path / "ledger.jsonl"
    result = snapshot_gate.gate(tmp_path, command=command, check=("true",), ledger=ledger)
    assert result.outcome == "unknown", result
