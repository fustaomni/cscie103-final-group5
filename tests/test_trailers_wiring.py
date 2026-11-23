# tests/test_trailers_wiring.py
"""D.540: the trailer decision is enforced where a commit is written, pushed and merged."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_gate_judges_every_commit_the_branch_adds() -> None:
    from check_all import GATES

    named = [spec for spec in GATES if spec.name == "declared trailers"]
    assert len(named) == 1, [spec.name for spec in GATES]
    gate = named[0]
    assert gate.command[-2:] == ("--range", "origin/develop..HEAD"), gate.command
    assert gate.runs_in_hooks, gate
    assert gate.runs_in_ci, gate


def test_the_commit_msg_hook_judges_the_held_message() -> None:
    hooks = (ROOT / "lefthook.yml").read_text(encoding="utf-8")
    assert "\ncommit-msg:\n" in hooks, "lefthook.yml declares no commit-msg hook"
    block = hooks.split("\ncommit-msg:\n", 1)[1].split("\npre-push:\n", 1)[0]
    assert "run: mise run commit:message {1}" in block, block
