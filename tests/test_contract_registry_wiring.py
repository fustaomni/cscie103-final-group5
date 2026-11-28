# tests/test_contract_registry_wiring.py
"""check:contract-registry runs on every commit, every push and in CI (D.611).

The pre-commit job is the fast path and has no glob, because a contract changes in commits that
touch anything else; the gate list is the push and CI path, which --no-verify cannot skip.
"""

from __future__ import annotations

from pathlib import Path

import yaml

import check_all

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "mise run check:contract-registry"


def test_every_commit_runs_check_contract_registry_without_a_glob() -> None:
    """No glob: the case worth catching is a commit touching something else."""
    hooks = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))
    jobs = hooks["pre-commit"]["jobs"]
    running = [job for job in jobs if job.get("run") == COMMAND]
    assert len(running) == 1
    assert "glob" not in running[0]


def test_every_push_and_ci_run_check_contract_registry() -> None:
    """The one gate list, so a commit made with --no-verify is still judged before it merges."""
    wanted = ("mise", "run", "check:contract-registry")
    gates = [gate for gate in check_all.GATES if gate.command == wanted]
    assert len(gates) == 1
    assert gates[0].runs_in_hooks
    assert gates[0].runs_in_ci
