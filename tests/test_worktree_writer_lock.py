# tests/test_worktree_writer_lock.py
"""A worktree runs one mutating task at a time, whatever the task (D.554).

The gateway keyed its lock by worktree and task, so two different mutating tasks interleaved
in one worktree. These proofs drive run_task.main itself: a holder run waits inside its task
while a second run is attempted, so they show what the gateway does, not how it is built.
The killed-holder proof uses a real child process and SIGKILL, so the release is the kernel's.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import run_task
from run_task import main, read_only_tasks
from spine import Decision

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
NEWLINE = chr(10)
HOLDER = "holder-task"
OTHER = "other-task"
TASKS = frozenset({HOLDER, OTHER})
SLOW = NEWLINE.join(
    (
        "import pathlib, time",
        "here = pathlib.Path(__file__).parent",
        "(here / 'started').write_text('started')",
        "while not (here / 'release').exists():",
        "    time.sleep(0.05)",
        "",
    )
)
FAST = NEWLINE.join(("print('ran')", ""))
# The verdict a child process builds for itself: monkeypatch never reaches a fresh interpreter.
PROCEED = (
    "PROCEED = Decision.model_validate({'contract': 'decision/v1', 'action': 'proceed',"
    " 'reason_code': 'ALL_RULES_PASS', 'verdict_digest': '0' * 64})"
)


def _proceed() -> Decision:
    """The toolchain and identity verdicts, injected: these proofs judge the lock, not the copy.

    mutation:check runs each killer in a copy of the tree with a scrubbed environment, where
    neither the toolchain nor the repository identity can be observed (as in the hub's D.729).
    """
    return Decision.model_validate(
        {
            "contract": "decision/v1",
            "action": "proceed",
            "reason_code": "ALL_RULES_PASS",
            "verdict_digest": "0" * 64,
        }
    )


def _script(tmp_path: Path, name: str, text: str) -> tuple[str, ...]:
    script = tmp_path / name
    script.write_text(text, encoding="utf-8")
    return (sys.executable, str(script))


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + 30
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} never appeared"
        time.sleep(0.05)


def _run(ledger: Path, task: str, launcher: tuple[str, ...]) -> int:
    return main(
        [task],
        ledger=ledger,
        launcher=launcher,
        declared=TASKS,
        read_only=frozenset(),
        signer=None,
        identity=_proceed,
        toolchain=_proceed,
    )


class _Holder:
    """A run of HOLDER, waiting inside its task until released."""

    def __init__(self, tmp_path: Path, ledger: Path) -> None:
        self._dir = tmp_path
        launcher = _script(tmp_path, "slow.py", SLOW)
        self.codes: list[int] = []
        self._thread = threading.Thread(
            target=lambda: self.codes.append(_run(ledger, HOLDER, launcher))
        )

    def __enter__(self) -> _Holder:
        self._thread.start()
        _wait_for(self._dir / "started")
        return self

    def __exit__(self, *_: object) -> None:
        (self._dir / "release").write_text("release", encoding="utf-8")
        self._thread.join(timeout=60)


def test_two_different_mutating_tasks_never_run_at_once_in_one_worktree(tmp_path: Path) -> None:
    """D.554: while one mutating task runs, another mutating task in its worktree is refused."""
    ledger = tmp_path / "ledger.jsonl"
    with _Holder(tmp_path, ledger):
        assert _run(ledger, OTHER, _script(tmp_path, "fast.py", FAST)) == 2


def test_mutating_tasks_in_different_worktrees_run_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.554: the lock is the worktree's, so another worktree's mutating task still runs."""
    ledger = tmp_path / "ledger.jsonl"
    other = tmp_path / "another-worktree"
    other.mkdir()
    with _Holder(tmp_path, ledger):
        monkeypatch.setattr(run_task, "ROOT", other)
        assert _run(ledger, OTHER, _script(tmp_path, "fast.py", FAST)) == 0


def test_the_refusal_names_the_task_holding_the_worktree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.554: a refused run is told which task holds its worktree."""
    ledger = tmp_path / "ledger.jsonl"
    with _Holder(tmp_path, ledger):
        capsys.readouterr()
        assert _run(ledger, OTHER, _script(tmp_path, "fast.py", FAST)) == 2
        refused = capsys.readouterr().out
    assert HOLDER in refused, refused


def test_a_killed_holder_frees_the_worktree(tmp_path: Path) -> None:
    """D.554: the kernel frees a killed holder's lock, so the worktree is never stuck."""
    ledger = tmp_path / "ledger.jsonl"
    slow = _script(tmp_path, "slow.py", SLOW)
    program = NEWLINE.join(
        (
            "import pathlib, sys",
            f"sys.path.insert(0, {str(SCRIPTS)!r})",
            "from run_task import main",
            "from spine import Decision",
            PROCEED,
            f"main([{HOLDER!r}], ledger=pathlib.Path({str(ledger)!r}), launcher={slow!r},"
            f" declared=frozenset({sorted(TASKS)!r}), read_only=frozenset(), signer=None,"
            " identity=lambda: PROCEED, toolchain=lambda: PROCEED)",
        )
    )
    child = subprocess.Popen([sys.executable, "-c", program])
    try:
        _wait_for(tmp_path / "started")
        child.kill()
        child.wait(timeout=30)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=30)
        (tmp_path / "release").write_text("release", encoding="utf-8")
    assert _run(ledger, OTHER, _script(tmp_path, "fast.py", FAST)) == 0


def test_plan_read_is_declared_read_only() -> None:
    """D.554: plan:read writes nothing in the checkout, so it takes no worktree lock."""
    assert "plan:read" in read_only_tasks(ROOT)
