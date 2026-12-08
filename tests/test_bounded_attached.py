# tests/test_bounded_attached.py
"""A bounded run attached to the terminal leaves the child's streams to it (D.679).

gh's device login writes its code to the terminal and reads Enter from it, so an attached run
captures nothing and the child's output reaches the caller's own streams.
"""

from __future__ import annotations

import sys

import pytest

from bounded import Exited, run


def test_an_attached_run_writes_to_the_terminal_not_a_pipe(
    capfd: pytest.CaptureFixture[str],
) -> None:
    """D.679: attached, the child writes to the caller's own stdout and nothing is captured."""
    done = run([sys.executable, "-c", "print('reached')"], deadline=30.0, attached=True)
    assert isinstance(done.termination, Exited), done
    assert done.termination.code == 0, done
    assert done.stdout == "", done.stdout
    assert "reached" in capfd.readouterr().out
