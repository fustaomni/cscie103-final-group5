# tests/test_worktree_continue.py
"""A stopped merge is concluded by a task that refuses remaining markers (D.31, D.298).

GROUNDED. "Leftover markers are the single most common way to ship a broken merge":
continue-plan/v1 records whether a rebase is in progress and which paths still hold
markers, and runs.worktree_continue refuses either problem. Only then are the resolved
paths staged and `git commit --no-edit` run with GIT_EDITOR=true, never opening an editor.

A MARKER IS ANY LINE THAT LOOKS LIKE ONE, as git's own `diff --check` judges it, not only a
whole block: a lone line left behind by a half-finished edit is refused too.

A REAL CONFLICT, BUILT LOCALLY: C.20's isolation keeps these git calls off this one.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import machine_trust
from merge_state import conflicts, continue_merge


@pytest.fixture(autouse=True)
def _bare_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global git config, as on a bare CI runner: the tests must not depend on the user's.

    GIT_CONFIG_GLOBAL would outrank HOME, but gitenv strips every GIT_* variable,
    so HOME and XDG_CONFIG_HOME decide where git looks for global configuration.
    """
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=check,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _conflicted(tmp_path: Path) -> Path:
    """main and feature change the same line; main is merged into feature and stops."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "merge.conflictStyle", "merge")
    # CI HAS NO IDENTITY TO GUESS. useConfigOnly makes git refuse to guess one here too,
    # so no machine's own identity can make this suite pass.
    _git(tmp_path, "config", "user.useConfigOnly", "true")
    # REPO-LOCAL IDENTITY, never global: the merge commit is made here, borrowing none.
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    (tmp_path / "f.txt").write_text("line1\nshared\nline3\n", encoding="utf-8")
    _git(tmp_path, "add", "f.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    (tmp_path / "f.txt").write_text("line1\nfeature\nline3\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "feature change")
    _git(tmp_path, "switch", "-q", "main")
    (tmp_path / "f.txt").write_text("line1\nmain\nline3\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "main change")
    _git(tmp_path, "switch", "-q", "feature")
    _git(tmp_path, "merge", "main", check=False)
    return tmp_path


def _conflicted_beside_a_clean_file(tmp_path: Path) -> Path:
    """As _conflicted, and g.txt changed on main alone, so the stopped merge staged it cleanly."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "merge.conflictStyle", "merge")
    _git(tmp_path, "config", "user.useConfigOnly", "true")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    (tmp_path / "f.txt").write_text("line1\nshared\nline3\n", encoding="utf-8")
    (tmp_path / "g.txt").write_text("before\n", encoding="utf-8")
    _git(tmp_path, "add", "f.txt", "g.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    (tmp_path / "f.txt").write_text("line1\nfeature\nline3\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "feature change")
    _git(tmp_path, "switch", "-q", "main")
    (tmp_path / "f.txt").write_text("line1\nmain\nline3\n", encoding="utf-8")
    (tmp_path / "g.txt").write_text("from main\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "main change")
    _git(tmp_path, "switch", "-q", "feature")
    _git(tmp_path, "merge", "main", check=False)
    return tmp_path


def test_a_merged_config_is_trusted_before_its_merge_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.451: a merge bringing a changed mise.ood.toml trusts it while the merge is still held.

    git runs commit-msg inside the merge commit and the hook runs mise, which refuses a changed
    config it does not trust, so trust comes first, at the content the merged commit holds.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.useConfigOnly", "true")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@example.invalid")
    (repo / "mise.ood.toml").write_text("[env]\\n", encoding="utf-8")
    _git(repo, "add", "mise.ood.toml")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "switch", "-q", "-c", "feature")
    (repo / "f.txt").write_text("feature\\n", encoding="utf-8")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "feature change")
    _git(repo, "switch", "-q", "main")
    (repo / "mise.ood.toml").write_text('[env]\\nREVIEWED = "on main"\\n', encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "main changes the mode")
    _git(repo, "switch", "-q", "feature")
    _git(repo, "merge", "--no-ff", "--no-commit", "main")
    held = repo / ".git" / "MERGE_HEAD"
    seen: list[tuple[str, bool]] = []

    def mise(command: list[str], *_: object) -> subprocess.CompletedProcess[str]:
        seen.append((Path(command[-1]).name, held.exists()))
        return subprocess.CompletedProcess(command, 0, "", "")

    real = machine_trust.trust

    def trust(
        checkout: Path,
        text: str,
        *,
        name: str = "mise.toml",
        allows: Callable[[str], bool] | None = None,
        **_: object,
    ) -> machine_trust.TrustDecision:
        events = tmp_path / "events"
        return real(checkout, text, name=name, allows=allows, run=mise, events=events)

    monkeypatch.setattr(machine_trust, "trust", trust)
    result = continue_merge(repo, ("D.999",))
    assert result.outcome == "finished", result.message
    assert seen == [("mise.ood.toml", True)], seen


def test_an_unstaged_tracked_change_is_refused_and_nothing_committed(tmp_path: Path) -> None:
    """D.294: an edit made after the merge stopped is named, never left out of the commit unseen."""
    repo = _conflicted_beside_a_clean_file(tmp_path)
    (repo / "f.txt").write_text("line1\nboth\nline3\n", encoding="utf-8")
    (repo / "g.txt").write_text("edited after the merge stopped\n", encoding="utf-8")
    before = _git(repo, "rev-parse", "HEAD")
    result = continue_merge(repo, ("D.999",))
    assert result.outcome == "refused", result.message
    assert "g.txt" in result.message, result.message
    assert _git(repo, "rev-parse", "HEAD") == before, "a commit was made"
    assert conflicts(repo).operation == "merge", "the merge was not left held"


def test_a_remaining_marker_is_refused(tmp_path: Path) -> None:
    repo = _conflicted(tmp_path)
    assert continue_merge(repo, ("D.999",)).outcome == "refused"
    assert conflicts(repo).operation == "merge"


def test_a_resolved_merge_is_concluded(tmp_path: Path) -> None:
    repo = _conflicted(tmp_path)
    (repo / "f.txt").write_text("line1\nboth\nline3\n", encoding="utf-8")
    result = continue_merge(repo, ("D.999",))
    assert (result.outcome, conflicts(repo).operation) == ("finished", "none"), result.message
    assert len(_git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3
    assert (repo / "f.txt").read_text(encoding="utf-8") == "line1\nboth\nline3\n"


def test_a_concluded_merge_names_its_plan_step(tmp_path: Path) -> None:
    """D.373: worktree:continue's merge commit carries Plan-Step, as the commit-msg hook asks."""
    repo = _conflicted(tmp_path)
    (repo / "f.txt").write_text("line1\nboth\nline3\n", encoding="utf-8")
    assert continue_merge(repo, ("D.999",)).outcome == "finished"
    assert "Plan-Step: D.999" in _git(repo, "log", "-1", "--format=%B")


def test_continue_with_no_step_for_its_branch_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.373: worktree:continue cannot name a step the plan lacks, so it stops before committing."""
    import json

    import merge_state
    import worktree

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path)
    monkeypatch.setattr(merge_state, "branch_steps", lambda branch, root: ())
    assert merge_state.main(["continue", "x"]) != 0
    assert json.loads(capsys.readouterr().out)["code"] == "step_unknown"


def test_continue_without_a_merge_is_refused(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    assert continue_merge(tmp_path, ("D.999",)).outcome == "refused"


def test_a_stray_marker_line_is_refused(tmp_path: Path) -> None:
    """A lone marker line is a leftover too: git's own rule, not only a whole block."""
    repo = _conflicted(tmp_path)
    stray = "line1\nboth\n>>>>>>> feature change\nline3\n"
    (repo / "f.txt").write_text(stray, encoding="utf-8")
    assert continue_merge(repo, ("D.999",)).outcome == "refused"
    assert conflicts(repo).operation == "merge"
