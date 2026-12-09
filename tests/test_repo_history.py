# tests/test_repo_history.py
"""Commit history is read by a task, as data (D.29).

GROUNDED. git's own %(trailers) takes key_value_separator and separator, which "make it
trivial to produce machine-readable (\0-delimited) output"; fields are NUL-separated
and each record opened by its own separator byte, and a commit's files come from
`git show --name-only -z`, so no subject or path can break the parse.

A REAL REPOSITORY, BUILT LOCALLY: C.20's isolation keeps these git calls off this one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from repo_history import carried, history, main


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    _git(tmp_path, "add", "a.txt")
    _git(tmp_path, "commit", "-q", "-m", "start")
    (tmp_path / "b c.txt").write_text("b\n", encoding="utf-8")
    _git(tmp_path, "add", "b c.txt")
    _git(
        tmp_path,
        "commit",
        "-q",
        "-m",
        "feat: add b",
        "-m",
        "A body line.",
        "-m",
        "Plan-Step: D.12\nPlan-Step: D.13",
    )
    return tmp_path


def test_history_is_filtered_by_subject(tmp_path: Path) -> None:
    """D.430: a subject pattern keeps only the matching commits, in one recorded read."""
    commits = history(_repo(tmp_path), "HEAD", 10, grep="^feat").commits
    assert [c.subject for c in commits] == ["feat: add b"]


def test_commits_come_back_with_subjects_trailers_and_files(tmp_path: Path) -> None:
    commits = history(_repo(tmp_path), "HEAD", 10).commits
    assert [c.subject for c in commits] == ["feat: add b", "start"]
    assert [(t.key, t.value) for t in commits[0].trailers] == [
        ("Plan-Step", "D.12"),
        ("Plan-Step", "D.13"),
    ]
    assert commits[0].files == ("b c.txt",)
    assert (commits[1].trailers, commits[1].files) == ((), ("a.txt",))


def test_a_merge_lists_the_files_it_brought_in(tmp_path: Path) -> None:
    """Git shows no files for a merge by default; first-parent shows what it brought in."""
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("base\n", encoding="utf-8")
    _git(tmp_path, "add", "base.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "side")
    (tmp_path / "side.txt").write_text("side\n", encoding="utf-8")
    _git(tmp_path, "add", "side.txt")
    _git(tmp_path, "commit", "-q", "-m", "side")
    _git(tmp_path, "switch", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    merge = history(tmp_path, "HEAD", 1).commits[0]
    assert (merge.subject, merge.files) == ("merge side", ("side.txt",))


def test_the_limit_is_respected(tmp_path: Path) -> None:
    assert len(history(_repo(tmp_path), "HEAD", 1).commits) == 1


def test_an_unknown_revision_is_refused() -> None:
    assert main(["no-such-revision-anywhere"]) == 2


def test_the_resolved_commit_is_recorded(tmp_path: Path) -> None:
    """D.268: the read names the commit its revision resolved to."""
    read = history(_repo(tmp_path), "HEAD", 10)
    assert read.resolved == read.commits[0].sha, read


def test_a_failed_file_listing_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D.268: a commit whose files git could not list is refused, never shown with none."""
    import repo_history

    repo = _repo(tmp_path)
    from gitenv import git as real

    def git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        if args[0] == "show":
            return subprocess.CompletedProcess(list(args), 128, "", "fatal: bad object")
        return real(*args, cwd=cwd)

    monkeypatch.setattr(repo_history, "git", git)
    with pytest.raises(ValueError, match="bad object"):
        history(repo, "HEAD", 10)


def test_a_truncated_read_says_so(tmp_path: Path) -> None:
    """D.268: a limit that cut the history short is reported, never left to be guessed."""
    repo = _repo(tmp_path)
    assert history(repo, "HEAD", 1).truncated is True
    assert history(repo, "HEAD", 10).truncated is False


def test_a_second_page_continues_where_the_first_ended(tmp_path: Path) -> None:
    """D.268: the first page names where the next begins, and the pages never overlap."""
    repo = _repo(tmp_path)
    first = history(repo, "HEAD", 1)
    assert first.next is not None, first
    second = history(repo, first.next, 1)
    shown = [commit.subject for commit in (*first.commits, *second.commits)]
    assert shown == ["feat: add b", "start"], shown


def test_an_option_shaped_carried_commit_is_refused(tmp_path: Path) -> None:
    """F.183: --carried refuses an option-shaped commit as data before git runs (D.267)."""
    outcome: str
    try:
        carried(tmp_path, "--output=x", "main")
        outcome = "resolved"
    except ValueError as refused:
        outcome = str(refused)
    assert "option-shaped" in outcome, outcome


def test_the_merge_that_carried_a_commit_is_read_as_data(tmp_path: Path) -> None:
    """F.183: the oldest merge on the branch's own line that holds the commit, as data."""
    _git(tmp_path, "init", "-q", "-b", "main")
    made: dict[str, str] = {}
    for name in ("base", "side", "more"):
        if name != "base":
            _git(tmp_path, "switch", "-q", "-c", name, "main")
        (tmp_path / f"{name}.txt").write_text(f"{name}\n", encoding="utf-8")
        _git(tmp_path, "add", f"{name}.txt")
        _git(tmp_path, "commit", "-q", "-m", name)
        # PINNED AS MADE: same-second commits have no date order, so none is found by position.
        made[name] = history(tmp_path, "HEAD", 1).commits[0].sha
        if name != "base":
            _git(tmp_path, "switch", "-q", "main")
            _git(tmp_path, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
    side, base = made["side"], made["base"]
    found = carried(tmp_path, side, "main")
    assert (found.subject, found.commit) == ("merge side", side), found
    assert carried(tmp_path, base, "main").merge is None
