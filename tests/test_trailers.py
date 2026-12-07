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


# Built from its words on purpose (D.552): no tracked file spells the co-author key out, and
# the undeclared-key rule, not a rule naming this key, is what refuses it.
CO_AUTHOR = "-".join(("Co", "Authored", "By"))
RECLONE = "re-clone the repository"


def _repo(tmp_path: Path) -> Path:
    """A develop branch with one clean commit, as a fresh clone holds it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (
        ("init", "-q", "-b", "develop"),
        ("config", "user.email", "dev@example.invalid"),
        ("config", "user.name", "dev"),
    ):
        assert git(*args, cwd=repo).returncode == 0, args
    _commit(repo, BODY + "Plan-Step: D.561\n")
    return repo


def _commit(repo: Path, message: str) -> None:
    made = git(
        "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", message, cwd=repo
    )
    assert made.returncode == 0, made.stderr


def test_a_merge_bringing_back_a_refused_line_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.561: history from an old clone, merged into a fresh branch, is refused by name."""
    repo = _repo(tmp_path)
    assert git("checkout", "-q", "-b", "old", cwd=repo).returncode == 0
    _commit(repo, BODY + f"Plan-Step: D.561\n{CO_AUTHOR}: Old <old@example.invalid>\n")
    assert git("checkout", "-q", "develop", cwd=repo).returncode == 0
    assert git("checkout", "-q", "-b", "feature/fresh", cwd=repo).returncode == 0
    _commit(repo, BODY + "Plan-Step: D.561\n")
    merged = git(
        "-c",
        "commit.gpgsign=false",
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "chore(merge): bring old work in\n\nPlan-Step: D.561",
        "old",
        cwd=repo,
    )
    assert merged.returncode == 0, merged.stderr
    code = _entry()(["--range", "develop..HEAD"], repo=repo)
    out = capsys.readouterr().out
    assert code != 0, out
    assert "ERR_TRAILER_REINTRODUCED" in out, out
    assert RECLONE in out, out


def test_a_branch_cut_from_current_history_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.561: a branch cut from current history, carrying only declared trailers, passes."""
    repo = _repo(tmp_path)
    assert git("checkout", "-q", "-b", "feature/fresh", cwd=repo).returncode == 0
    _commit(repo, BODY + "Plan-Step: D.561\n")
    code = _entry()(["--range", "develop..HEAD"], repo=repo)
    out = capsys.readouterr().out
    assert code == 0, out


def test_a_co_author_is_refused_as_an_undeclared_trailer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.552: a co-author trailer is an undeclared key, refused by the one allowlist rule."""
    stranger = f"{CO_AUTHOR}: A Stranger <stranger@example.invalid>"
    code, out = _judged(tmp_path, capsys, f"Plan-Step: D.540\n{stranger}")
    assert code != 0, out
    assert "ERR_TRAILER_UNDECLARED" in out, out


def test_the_declaration_names_plan_step_alone() -> None:
    """D.552: Plan-Step is the only trailer key a commit message may carry."""
    declared = importlib.import_module("commit_message").declaration()
    assert tuple(declared.keys) == ("Plan-Step",), declared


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
