# tests/test_trailers.py
"""A commit message carries only the trailers contracts/trailers.toml declares (D.540).

An allowlist names what may appear and refuses the rest, so no rule ever spells out a trailer
it forbids. Messages are read through git's own trailer parser, as plan:trailers reads them.
"""

from __future__ import annotations

import importlib
import importlib.util
from collections.abc import Callable
from pathlib import Path

import pytest

from gitenv import git

BODY = "fix(scope): a subject\n\nA body line.\n\n"


def _entry() -> Callable[..., int]:
    assert importlib.util.find_spec("commit_message") is not None, "scripts/commit_message.py"
    entry: Callable[..., int] = importlib.import_module("commit_message").main
    return entry


def _judged(tmp_path: Path, capsys: pytest.CaptureFixture[str], trailers: str) -> tuple[int, str]:
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text(BODY + trailers + "\n", encoding="utf-8")
    code = _entry()([str(message)])
    return code, capsys.readouterr().out


def test_an_undeclared_trailer_key_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.540: a key contracts/trailers.toml does not declare is refused."""
    code, out = _judged(tmp_path, capsys, "Plan-Step: D.540\nReviewed-Twice-By: someone")
    assert code != 0, out
    assert "ERR_TRAILER_UNDECLARED" in out, out


def test_a_co_author_outside_the_collaborators_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.540: a co-author whose address is not a declared collaborator is refused."""
    stranger = "Co-Authored-By: A Stranger <stranger@example.invalid>"
    code, out = _judged(tmp_path, capsys, f"Plan-Step: D.540\n{stranger}")
    assert code != 0, out
    assert "ERR_TRAILER_COAUTHOR" in out, out


def test_a_session_link_in_the_message_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.540: a link in any trailer value is refused."""
    code, out = _judged(tmp_path, capsys, "Plan-Step: D.540 https://example.invalid/session/1")
    assert code != 0, out
    assert "ERR_TRAILER_LINK" in out, out


def test_a_message_with_only_declared_trailers_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.540: a message naming only declared trailers passes."""
    code, out = _judged(tmp_path, capsys, "Plan-Step: D.540")
    assert code == 0, out


def test_pre_push_refuses_a_pushed_commit_with_an_undeclared_trailer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.540: over a range, as pre-push and CI judge it, a saved commit is refused too."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (
        ("init", "-q", "-b", "develop"),
        ("config", "user.email", "dev@example.invalid"),
        ("config", "user.name", "dev"),
    ):
        assert git(*args, cwd=repo).returncode == 0, args
    message = BODY + "Plan-Step: D.540\nReviewed-Twice-By: someone\n"
    made = git(
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-q",
        "--allow-empty",
        "--no-verify",
        "-m",
        message,
        cwd=repo,
    )
    assert made.returncode == 0, made.stderr
    code = _entry()(["--range", "HEAD"], repo=repo)
    out = capsys.readouterr().out
    assert code != 0, out
    assert "ERR_TRAILER_UNDECLARED" in out, out
