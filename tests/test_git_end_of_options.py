# tests/test_git_end_of_options.py
"""A caller's revision never reaches git as an option (D.267).

git keeps parsing options past positional arguments, so a revision starting with a dash is read
as one: --output=<path> opens and truncates that path before git sees no revision was named.
history() refuses such a revision as data before git runs, and passes every other one after
--end-of-options.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from end_of_options_audit import judge, observe
from gitenv import git
from repo_history import history

IDENTITY = ("-c", "user.name=proof", "-c", "user.email=proof")
NEWLINE = chr(10)


def _planted(root: Path, *lines: str) -> Path:
    """A scripts/ tree holding one planted module, joined with chr(10) (M60)."""
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "planted.py").write_text(NEWLINE.join(lines) + NEWLINE, encoding="utf-8")
    return root


def _repository(tmp_path: Path) -> Path:
    """A real repository holding one commit, so a refusal is never a missing history."""
    root = tmp_path / "repository"
    root.mkdir()
    assert git("init", "--quiet", cwd=root).returncode == 0
    made = git(*IDENTITY, "commit", "--allow-empty", "--quiet", "-m", "chore: first", cwd=root)
    assert made.returncode == 0, made.stderr
    return root


def test_an_option_shaped_revision_is_refused(tmp_path: Path) -> None:
    """D.267: refused as data, by name, not answered as a revision git could not find."""
    root = _repository(tmp_path)
    with pytest.raises(ValueError, match="option-shaped"):
        history(root, "--all", 5)


def test_an_output_revision_writes_no_file(tmp_path: Path) -> None:
    """D.267: the payload a 2026 argument-injection CVE used writes nothing here."""
    root = _repository(tmp_path)
    leaked = tmp_path / "leaked"
    with pytest.raises(ValueError, match="option-shaped"):
        history(root, f"--output={leaked}", 1)
    assert not leaked.exists()


def test_every_git_call_with_a_caller_value_ends_options() -> None:
    """D.267: the repository's own scripts, judged for real; a failure lists every open call."""
    inventory = observe()
    assert inventory.files_scanned > 0, inventory
    assert inventory.calls, "no git call takes a caller's value, so nothing was judged"
    open_calls = [call for call in inventory.calls if not call.options_ended]
    listed = NEWLINE.join(
        f"{call.path}:{call.line} {call.function}({call.parameter})" for call in open_calls
    )
    if open_calls:
        pytest.fail(f"{len(open_calls)} open call(s):{NEWLINE}{listed}", pytrace=False)
    assert judge().action == "proceed"


def test_a_caller_value_before_options_end_is_refused(tmp_path: Path) -> None:
    """D.267: runs.end_of_options refuses a parameter git could read as an option."""
    root = _planted(
        tmp_path,
        "from gitenv import git",
        "def show(revision):",
        '    return git("show", revision)',
    )
    decision = judge(root)
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_END_OF_OPTIONS_MISSING", decision


def test_a_caller_value_after_options_end_is_accepted(tmp_path: Path) -> None:
    """D.267: the same call, with options ended first, proceeds."""
    root = _planted(
        tmp_path,
        "from gitenv import git",
        "def show(revision):",
        '    return git("show", "--end-of-options", revision)',
    )
    assert judge(root).action == "proceed"
