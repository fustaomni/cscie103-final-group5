# tests/test_gh_scope.py
"""auth:gh-scope changes one gh token scope contracts/gh-scopes.toml declares (D.674).

The token's scopes and the change are injected at the task's boundary, so no proof reaches
GitHub or opens a browser.
"""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Sequence

import pytest

import gh_scope
from bounded import BoundedResult
from bounded import run as bounded_run
from gh_scope import main
from gh_scope import refresh as refresh_scope


class _Refresh:
    """Records each change asked of it, and makes none."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    def __call__(self, action: str, scope: str) -> bool:
        self.asked.append((action, scope))
        return True


def _run(
    capsys: pytest.CaptureFixture[str], args: list[str], reads: list[tuple[str, ...]]
) -> tuple[int, _Refresh, dict[str, object]]:
    refresh = _Refresh()
    seen = iter(reads)
    code = main(args, read=lambda: next(seen), change=refresh)
    out = capsys.readouterr().out
    assert out, f"auth:gh-scope printed nothing and exited {code}"
    outcome: dict[str, object] = json.loads(out)
    return code, refresh, outcome


def test_an_undeclared_scope_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """D.674: a scope gh-scopes.toml does not declare is refused, and gh is never asked."""
    code, refresh, outcome = _run(capsys, ["add", "admin:org"], [("repo",), ("repo",)])
    assert (code, refresh.asked) == (2, []), outcome
    assert "admin:org" in str(outcome["message"]), outcome


def test_a_granted_scope_is_read_back(capsys: pytest.CaptureFixture[str]) -> None:
    """D.674: after gh is asked, the token's scopes are read again and reported."""
    reads = [("repo",), ("delete_repo", "repo")]
    code, refresh, outcome = _run(capsys, ["add", "delete_repo"], reads)
    data = outcome["data"]
    assert isinstance(data, dict), outcome
    after = data.get("after") or []
    assert (code, refresh.asked) == (0, [("add", "delete_repo")]), outcome
    assert "delete_repo" in after, outcome


class _Approve:
    """Records what gh would be asked and for how long, and approves without a browser (D.677)."""

    def __init__(self) -> None:
        self.asked: list[tuple[list[str], float]] = []

    def __call__(self, argv: list[str], deadline: float) -> bool:
        self.asked.append((argv, deadline))
        return True


def test_the_refresh_copies_its_code_to_the_clipboard(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.677: gh copies its one-time code, and the person is told where to paste it first."""
    approve = _Approve()
    assert refresh_scope("add", "delete_repo", approve=approve)
    assert len(approve.asked) == 1, approve.asked
    argv, _deadline = approve.asked[0]
    assert "--clipboard" in argv, argv
    assert "github.com/login/device" in capsys.readouterr().err


def test_the_refresh_waits_long_enough_for_a_person() -> None:
    """D.677: gh waits as long as GitHub keeps its one-time code alive, 900 s, never 60 s."""
    approve = _Approve()
    assert refresh_scope("remove", "delete_repo", approve=approve)
    assert len(approve.asked) == 1, approve.asked
    _argv, deadline = approve.asked[0]
    assert deadline >= 900.0, deadline


class _Runner:
    """Records how gh would be run, and runs an empty Python in its place (D.679)."""

    def __init__(self) -> None:
        self.asked: list[dict[str, object]] = []

    def __call__(self, argv: Sequence[str], **options: object) -> BoundedResult:
        self.asked.append({"argv": list(argv), **options})
        return bounded_run([sys.executable, "-c", ""], deadline=30.0)


def test_the_refresh_runs_attached_to_the_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.679: gh runs on the person's own terminal, so its code and its prompt reach them."""
    runner = _Runner()
    monkeypatch.setattr(gh_scope, "run", runner)
    monkeypatch.setattr(gh_scope, "_terminal", lambda: True)
    assert refresh_scope("add", "delete_repo")
    assert len(runner.asked) == 1, runner.asked
    assert runner.asked[0].get("attached") is True, runner.asked


def test_a_refresh_without_a_terminal_is_refused_before_gh_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.679: with no terminal on stdin or stderr, gh never starts and the person is told."""
    runner = _Runner()
    monkeypatch.setattr(gh_scope, "run", runner)
    monkeypatch.setattr(gh_scope, "_terminal", lambda: False)
    assert not refresh_scope("add", "delete_repo")
    assert runner.asked == [], runner.asked
    assert "terminal" in capsys.readouterr().err


def test_a_refresh_with_stdin_from_a_pipe_never_starts_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    """D.679: the streams themselves are asked; stdin from a pipe is not the person's terminal."""
    runner = _Runner()
    monkeypatch.setattr(gh_scope, "run", runner)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    assert not refresh_scope("add", "delete_repo")
    assert runner.asked == [], runner.asked
