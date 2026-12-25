# tests/test_gateway_terminal.py
"""The gateway gives a task a terminal when it has one, and keeps pipes otherwise (D.682).

An interactive task such as auth:gh-scope asks the person through the terminal, so a gateway
that reads every task through a pipe refuses it; the record keeps what the terminal showed.
"""

from __future__ import annotations

import hashlib
import os
import sys
import uuid

import pytest

import gateway_runner

ISATTY = "import os; print(os.isatty(1), os.isatty(2))"
ARGV = "import sys; print(' '.join(sys.argv[1:]))"
SHOWN = "print('shown')"


def _on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gateway's own stdout and stderr report a terminal, as in a person's shell."""
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)


def test_a_task_runs_on_a_terminal_when_the_gateway_has_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D.682: with the gateway on a terminal, the task's stdout and stderr are a terminal too."""
    _on_a_terminal(monkeypatch)
    run = gateway_runner.launch("probe", (), (sys.executable, "-c", ISATTY), uuid.uuid4().hex)
    assert run.exit_code == 0, run
    assert run.tail == ("True True",), run.tail


def test_a_redirected_gateway_keeps_pipes() -> None:
    """D.682: with its output redirected, the task keeps pipes, so a pipeline sees no terminal."""
    run = gateway_runner.launch("probe", (), (sys.executable, "-c", ISATTY), uuid.uuid4().hex)
    assert run.tail == ("False False",), run.tail


def test_the_terminal_launch_asks_mise_for_raw_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.682: on a terminal the launcher runs the task raw, so mise reads nothing by line."""
    _on_a_terminal(monkeypatch)
    launcher = (sys.executable, "-c", ARGV, "run")
    run = gateway_runner.launch("probe", ("a",), launcher, uuid.uuid4().hex)
    assert run.tail == ("run --raw probe a",), run.tail


def test_the_record_keeps_what_the_terminal_showed(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.682: the record digests the bytes the terminal showed, its line endings included."""
    _on_a_terminal(monkeypatch)
    run = gateway_runner.launch("probe", (), (sys.executable, "-c", SHOWN), uuid.uuid4().hex)
    assert run.output_sha256 == hashlib.sha256(b"shown\r\n").hexdigest(), run
    assert run.output_lines == 1


class _LateTask:
    """A task that writes once while running, then once more just before it exits."""

    def __init__(self, sink: int) -> None:
        self.sink = sink
        self.answers: list[int | None] = [None, 0]

    def poll(self) -> int | None:
        os.write(self.sink, b"a" if self.answers[0] is None else b"b")
        return self.answers.pop(0)


def test_the_terminal_is_read_until_the_task_has_exited_and_nothing_is_left() -> None:
    """F.267: output written while the task runs, and just before it exits, is all read."""
    source, sink = os.pipe()
    try:
        shown = b"".join(gateway_runner._chunks(source, _LateTask(sink)))
    finally:
        os.close(source)
        os.close(sink)
    assert shown == b"ab", shown
