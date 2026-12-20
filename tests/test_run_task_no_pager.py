# tests/test_run_task_no_pager.py
"""F.250: no recorded task ever waits on a pager (ported from the hub's D.790 at f00e48c).

gateway_runner starts each task on a pseudo-terminal, so git saw a terminal and `mise run run
status` opened less, which stalled an unattended run until someone pressed q. run_task sets the
environment every task inherits, so no tool in it pages its output, whoever runs it.
"""

from __future__ import annotations

import os

import pytest

import run_task
from spine import Decision

PROCEED = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)


def test_every_task_is_launched_with_no_pager(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.250: at the moment a task starts, GIT_PAGER and PAGER are cat, whatever they were."""
    monkeypatch.delenv("GIT_PAGER", raising=False)
    monkeypatch.setenv("PAGER", "less")
    seen: dict[str, str | None] = {}

    class _Ran:
        exit_code = 0

    def launch(task: str, arguments: tuple[str, ...], launcher: object, run_id: str) -> _Ran:
        seen.update({name: os.environ.get(name) for name in ("GIT_PAGER", "PAGER")})
        return _Ran()

    monkeypatch.setattr(run_task, "launch", launch)
    monkeypatch.setattr(run_task, "observed_tree", lambda: "tree")
    monkeypatch.setattr(run_task, "outcome_of", lambda run: None)
    monkeypatch.setattr(run_task, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(run_task, "_summarise", lambda *args: None)
    assert run_task._launch("status", (), PROCEED, None, None, ("mise", "run")) == 0
    assert seen == {"GIT_PAGER": "cat", "PAGER": "cat"}


def test_the_no_pager_environment_names_both_pagers() -> None:
    """F.250: git reads GIT_PAGER first and other tools read PAGER, so both are set."""
    environ: dict[str, str] = {"GIT_PAGER": "less -R", "PAGER": "more"}
    run_task.unpaged(environ)
    assert environ == {"GIT_PAGER": "cat", "PAGER": "cat"}
