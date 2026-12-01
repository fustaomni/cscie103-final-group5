# tests/test_gate_reuse.py
"""One tree is gated once per place: a clean pass the ledger holds for it is reused (D.519).

The pre-push hook and pr's snapshot gate each re-ran the offline gate on a tree check had
already proven. A pass is reused only for the same tree, only from a clean run, and only
from a ledger whose hash chain holds; CI still runs every gate from a fresh checkout.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import pre_push_gate
import publish_push
import run_task
from command_outcome import CommandOutcome
from gate_reuse import passed_for_tree
from gitenv import git
from run_ledger import RunRecord, append
from snapshot_gate import gate

TREE = "c" * 40
OTHER = "d" * 40


def _outcome(task: str, outcome: str = "success") -> CommandOutcome:
    return CommandOutcome.model_validate(
        {"command": task, "outcome": outcome, "code": "gates", "message": "gates", "data": {}}
    )


def _record(ledger: Path, tree: str, *, clean: bool = True, task: str = "check") -> None:
    append(_outcome(task), ledger=ledger, signer=None, observed=(tree, clean))


def test_a_pass_recorded_for_the_same_tree_is_reused(tmp_path: Path) -> None:
    """A clean pass of either gate for this tree is the pass the hook would have produced."""
    ledger = tmp_path / "ledger.jsonl"
    assert not passed_for_tree(TREE, ledger)
    _record(ledger, TREE, task="check:offline")
    assert passed_for_tree(TREE, ledger)


def test_a_changed_tree_runs_the_gate(tmp_path: Path) -> None:
    """Another tree, a dirty run, or a newer failure for the tree is never reused."""
    ledger = tmp_path / "ledger.jsonl"
    _record(ledger, TREE)
    assert not passed_for_tree(OTHER, ledger)
    _record(ledger, OTHER, clean=False)
    assert not passed_for_tree(OTHER, ledger)
    append(_outcome("check", "failed"), ledger=ledger, signer=None, observed=(TREE, True))
    assert not passed_for_tree(TREE, ledger)


def test_a_pass_in_a_broken_ledger_is_not_reused(tmp_path: Path) -> None:
    """An edited record breaks the chain, and nothing a broken ledger holds is trusted."""
    ledger = tmp_path / "ledger.jsonl"
    _record(ledger, OTHER)
    _record(ledger, TREE)
    first, second = ledger.read_text(encoding="utf-8").splitlines()
    tampered = first.replace('"check"', '"check:offline"')
    ledger.write_text(f"{tampered}\\n{second}\\n", encoding="utf-8")
    assert not passed_for_tree(TREE, ledger)


def test_the_snapshot_gate_reuses_a_pass_for_its_tree(tmp_path: Path) -> None:
    """A tree the ledger holds a clean pass for is not snapshotted and gated again.

    HERMETIC: the proof gates a throwaway repository of its own, so it holds wherever it runs,
    including the copy mutation:check runs it in.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", cwd=repo)
    identity = ("-c", "user.name=proof", "-c", "user.email=proof@example.invalid")
    unsigned = ("-c", "commit.gpgsign=false")
    committed = ("commit", "-q", "--allow-empty", "-m", "tree")
    git(*identity, *unsigned, *committed, cwd=repo)
    ledger = tmp_path / "ledger.jsonl"
    tree = git("rev-parse", "HEAD^{tree}", cwd=repo).stdout.strip()
    _record(ledger, tree)
    result = gate(repo, command=("false",), check=("true",), ledger=ledger)
    assert result.outcome == "passed", result
    assert result.tree == tree, result
    assert "reused" in result.reason, result


def test_a_run_records_the_tree_it_started_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gateway records the tree it observed before the task ran, never one seen after."""
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(run_task, "observed_tree", lambda: (TREE, True))
    code = run_task.main(
        ["ok"],
        ledger=ledger,
        launcher=("true",),
        declared=frozenset({"ok"}),
        read_only=frozenset({"ok"}),
        signer=None,
    )
    assert code == 0, code
    last = ledger.read_text(encoding="utf-8").splitlines()[-1]
    record = RunRecord.model_validate_json(last)
    assert (record.tree, record.clean) == (TREE, True), record


def test_publish_gates_through_the_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """pr's publication hands its snapshot gate the ledger, so a proven tree is not gated again."""
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(publish_push, "default_ledger", lambda: ledger)
    gating = publish_push.gating(("gate",))
    assert gating.keywords == {"command": ("gate",), "ledger": ledger}, gating


def test_the_pre_push_gate_reuses_a_clean_pass_for_its_tree(tmp_path: Path) -> None:
    """The hook passes a tree a clean gate run already passed, without running it again."""
    ledger = tmp_path / "ledger.jsonl"
    _record(ledger, TREE, task="check:offline")
    ran: list[str] = []

    def gate() -> int:
        ran.append("gate")
        return 1

    assert pre_push_gate.main([], ledger=ledger, observe=lambda: (TREE, True), run=gate) == 0
    assert ran == [], ran
