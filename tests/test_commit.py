# tests/test_commit.py
"""Committing is a project operation, and it was never captured.

WHAT THIS FIXES. Every commit in this repository has been made by hand as
`git commit --file /tmp/commit-msg.txt --no-verify`. Two defects in one habit:

    NOT A TASK      mise.toml states that every project operation is a task,
                    "not a remembered command, not a paste from scrollback".
                    The single most frequent operation here was the exception.

    --no-verify     the pre-commit hooks -- start:check, fmt, lint -- have been
                    skipped on EVERY commit. The gate was only ever reached at
                    push time, so a protected-branch commit or an unformatted
                    file was caught late or not at all.

NAMED PATHS, NEVER -A. `git add -A` swept a stray zero-byte file into a commit
earlier in this project; the hygiene gate exists because of it. Naming the paths
makes what is committed a decision rather than whatever the tree happened to
hold.

THE OUTCOME IS AN ENVELOPE. This is the first consumer of command-outcome/v1:
a refusal carries a machine code and exits 2, a failure exits 1, and a caller
branches without reading prose.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from pathlib import Path

import pytest

from command_outcome import CommandOutcome
from commit import (
    CONVENTIONAL_SUBJECT,
    PROTECTED,
    execute_commit,
    main,
    plan_commit,
)
from nonvacuous import nonempty


def plan(
    *,
    branch: str = "feature/a-command-reports-as-data",
    message: str = "feat(contracts): a command reports as data",
    paths: tuple[str, ...] = ("scripts/command_outcome.py",),
) -> CommandOutcome:
    """A valid commit plan, with the field under test overridden."""
    return plan_commit(branch=branch, message=message, paths=paths)


# --- the protected-branch guard -------------------------------------------------


def test_a_protected_branch_is_refused() -> None:
    """GitFlow: work happens on a feature branch cut from origin/develop.

    start:check already refuses this, and --no-verify meant it never ran.
    """
    for branch in nonempty(sorted(PROTECTED)):
        outcome = plan(branch=branch)
        assert outcome.outcome == "refused"
        assert outcome.code == "protected_branch"
        assert branch in outcome.message


def test_a_feature_branch_is_allowed() -> None:
    assert plan().outcome == "success"


# --- the message ----------------------------------------------------------------


def test_a_conventional_subject_is_required() -> None:
    """The repository's history is conventional commits throughout.

    A subject that does not parse is refused BEFORE anything is staged, so a
    rejected message never leaves a half-staged index behind.
    """
    for subject in ("added a thing", "FEAT: shouting", "feat no scope colon", ""):
        outcome = plan(message=subject)
        assert outcome.outcome == "refused"
        assert outcome.code == "unconventional_subject"


def test_every_conventional_type_is_accepted() -> None:
    for kind in ("feat", "fix", "refactor", "test", "docs", "chore", "ci", "build", "perf"):
        assert plan(message=f"{kind}(scope): a subject").outcome == "success"


def test_a_scope_is_optional() -> None:
    assert plan(message="fix: a subject with no scope").outcome == "success"


def test_the_subject_pattern_is_anchored() -> None:
    """An unanchored pattern would accept prose that merely CONTAINS a type."""
    assert CONVENTIONAL_SUBJECT.match("feat(x): y") is not None
    assert CONVENTIONAL_SUBJECT.match("this is not a feat(x): subject") is None


# --- the paths ------------------------------------------------------------------


def test_no_paths_is_refused() -> None:
    """Committing nothing and reporting success is the shape this repository
    keeps removing: a command that claims an effect it did not have."""
    outcome = plan(paths=())
    assert outcome.outcome == "refused"
    assert outcome.code == "no_paths_named"


def test_a_path_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    """A mistyped path would otherwise stage nothing and commit nothing, while
    the command reported success."""
    outcome = plan_commit(
        branch="feature/x",
        message="feat(x): y",
        paths=("scripts/does_not_exist.py",),
        root=tmp_path,
    )
    assert outcome.outcome == "refused"
    assert outcome.code == "path_not_found"
    assert "does_not_exist" in outcome.message


def test_the_plan_names_every_path_it_would_stage() -> None:
    """The data carries what the command WOULD do, so a caller can show it
    before it happens."""
    outcome = plan(paths=("scripts/command_outcome.py", "tests/test_command_outcome.py"))
    assert outcome.data["paths"] == [
        "scripts/command_outcome.py",
        "tests/test_command_outcome.py",
    ]


# --- the envelope ---------------------------------------------------------------


def test_the_plan_is_an_envelope() -> None:
    outcome = plan()
    assert outcome.contract == "command-outcome/v1"
    assert outcome.command == "commit"


def test_a_refusal_exits_two_and_a_success_exits_zero() -> None:
    """A caller branches on the exit code without parsing a word, and a refusal
    is distinguishable from a crash."""
    assert plan().exit_code == 0
    assert plan(branch="develop").exit_code == 2


# --- the amend --------------------------------------------------------------------


def _git_that_commits() -> Callable[[list[str]], tuple[int, str]]:
    """A git that commits: HEAD is b... before the commit and a... after it; no merge is held."""
    committed: list[bool] = []

    def git(argv: list[str]) -> tuple[int, str]:
        if "MERGE_HEAD" in argv:
            return 1, ""
        if argv == ["diff", "--cached", "--quiet"]:
            return 1, ""
        if argv[:1] == ["commit"]:
            committed.append(True)
        if argv == ["rev-parse", "HEAD"]:
            return 0, ("a" if committed else "b") * 40
        return 0, ""

    return git


def test_a_commit_reports_the_sha_it_created(tmp_path: Path) -> None:
    """D.124: the outcome names the commit it created, as data."""
    (tmp_path / "a.txt").write_text("a\\n", encoding="utf-8")
    git = _git_that_commits()
    done = execute_commit("feature/x", "feat(x): a", ["a.txt"], git=git, root=tmp_path)
    assert done.data.get("sha") == "a" * 40, done


def test_a_commit_reports_the_parent_it_was_made_on(tmp_path: Path) -> None:
    """D.124: the outcome names the parent it was made on, read before the commit."""
    (tmp_path / "a.txt").write_text("a\\n", encoding="utf-8")
    git = _git_that_commits()
    done = execute_commit("feature/x", "feat(x): a", ["a.txt"], git=git, root=tmp_path)
    assert done.data.get("parent") == "b" * 40, done


# WHAT LEFTHOOK PRINTS AFTER A COMMIT: each job it ran, a check for a pass, a glove for a fail.
PASSED = "summary: (done in 0.30 seconds)\n✔️ branch (0.06 seconds)\n✔️ lint (0.09 seconds)\n"
REFUSED = (
    "summary: (done in 2.30 seconds)\n✔️ branch (0.06 seconds)\n🥊 types (staged) (2.14 seconds)\n"
)


def _git_with_hooks(output: str, code: int) -> Callable[[list[str]], tuple[int, str]]:
    """A git whose commit prints lefthook's summary and exits with the code given."""
    base = _git_that_commits()

    def git(argv: list[str]) -> tuple[int, str]:
        answered = base(argv)
        return (code, output) if argv[:1] == ["commit"] else answered

    return git


def test_a_commit_reports_each_hook_job_that_judged_it(tmp_path: Path) -> None:
    """D.124: the outcome names every hook job that judged the commit, as data."""
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    git = _git_with_hooks(PASSED, 0)
    done = execute_commit("feature/x", "feat(x): a", ["a.txt"], git=git, root=tmp_path)
    assert done.data.get("hooks") == ["branch", "lint"], done


def test_a_refused_commit_names_the_hook_job_that_refused_it(tmp_path: Path) -> None:
    """D.124: a commit a hook refused names that job, so the refusal is read as data."""
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    git = _git_with_hooks(REFUSED, 1)
    done = execute_commit("feature/x", "feat(x): a", ["a.txt"], git=git, root=tmp_path)
    assert done.data.get("refused_by") == ["types (staged)"], done


def test_an_already_recorded_change_is_reported_nothing_to_commit(tmp_path: Path) -> None:
    """D.508: a change already recorded is nothing_to_commit, found before git is asked."""
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    calls: list[list[str]] = []

    def git(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if "MERGE_HEAD" in argv:
            return 1, ""
        if argv[:1] == ["commit"]:
            return 1, "nothing to commit, working tree clean"
        if argv == ["rev-parse", "HEAD"]:
            return 0, "b" * 40
        return 0, ""

    done = execute_commit("feature/x", "feat(x): a", ["a.txt"], git=git, root=tmp_path)
    assert done.code == "nothing_to_commit", done
    assert not [argv for argv in calls if argv[:1] == ["commit"]], calls


def _never(argv: list[str]) -> tuple[int, str]:
    """A git that runs nothing: every call succeeds, so this repository is never touched."""
    del argv
    return 0, ""


def test_the_commit_task_has_no_way_to_amend() -> None:
    """A commit is only ever followed by a new one (D.299).

    An amend replaces the commit HEAD names, so every worktree, CI run, signed record and plan
    trailer already holding the old one points at nothing. A wrong commit is corrected by the
    next commit, never rewritten; D.297's audit refuses commit --amend in any script.
    """
    argv = ["--message", "fix: x", "--path", "README.md", "--amend"]
    with pytest.raises(SystemExit) as refused:
        main(argv, branch="feature/x", git=_never)
    assert refused.value.code == 2, refused.value
    assert "amend" not in inspect.signature(execute_commit).parameters


def _git_with_a_staged_deletion(
    calls: list[list[str]], *, in_head: bool
) -> Callable[[list[str]], tuple[int, str]]:
    """A git whose index no longer holds gone.txt; HEAD holds it only when in_head (F.188)."""
    base = _git_that_commits()

    def git(argv: list[str]) -> tuple[int, str]:
        calls.append(argv)
        if argv[:2] == ["ls-files", "--error-unmatch"]:
            return 1, "error: pathspec 'gone.txt' did not match any file(s) known to git"
        if argv == ["cat-file", "-e", "HEAD:gone.txt"]:
            return (0, "") if in_head else (128, "fatal: path 'gone.txt' does not exist in 'HEAD'")
        if argv[:1] == ["add"] and "gone.txt" in argv:
            return 128, "fatal: pathspec 'gone.txt' did not match any files"
        return base(argv)

    return git


def test_a_named_staged_deletion_is_committed(tmp_path: Path) -> None:
    """F.188: a deletion source:apply staged is committed by naming it, staged by rm --cached."""
    calls: list[list[str]] = []
    git = _git_with_a_staged_deletion(calls, in_head=True)
    done = execute_commit("feature/x", "fix(x): drop gone", ["gone.txt"], git=git, root=tmp_path)
    assert done.code == "committed", done
    assert ["rm", "--cached", "--ignore-unmatch", "--quiet", "--", "gone.txt"] in calls, calls


def test_a_named_path_git_does_not_track_is_still_refused(tmp_path: Path) -> None:
    """F.188: a missing path neither the index nor HEAD holds is still a typo, refused by name."""
    calls: list[list[str]] = []
    git = _git_with_a_staged_deletion(calls, in_head=False)
    done = execute_commit("feature/x", "fix(x): drop gone", ["gone.txt"], git=git, root=tmp_path)
    assert done.code == "path_not_found", done
    assert not [argv for argv in calls if argv[:1] == ["commit"]], calls
