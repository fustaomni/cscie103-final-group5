# tests/test_pr_no_checks.py
"""pr dispatches the gate on a head where no check at all registers (F.123).

A dropped pull_request event leaves a head with nothing registered. pr gave up there, before
the F.111 dispatch was ever reached; now the gate is dispatched on the head at once.
"""

from __future__ import annotations

from typing import NoReturn

import pytest

import pr


class _StoppedError(Exception):
    """Raised where the merge would go on to wait for the dispatched gate's verdict."""


def _stop(*_args: object, **_kwargs: object) -> NoReturn:
    raise _StoppedError


def test_a_head_with_no_check_at_all_gets_the_gate_dispatched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.123: nothing registered, so the gate is dispatched on the head with no grace."""
    dispatched: list[tuple[int | None, float]] = []

    def dispatch(number: int | None = None, grace: float = 120.0) -> bool:
        dispatched.append((number, grace))
        return True

    monkeypatch.setattr(pr, "wait_for_checks_to_register", lambda deadline, *named: False)
    monkeypatch.setattr(pr, "dispatch_head_gate", dispatch)
    monkeypatch.setattr(pr, "wait_for_checks", _stop)
    with pytest.raises(_StoppedError):
        pr.merge_when_green(7)
    assert dispatched == [(7, 0.0)], dispatched
