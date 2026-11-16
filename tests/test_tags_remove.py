# tests/test_tags_remove.py
"""tags:remove removes stray tags here and on origin, never a release (D.347).

Ported from cs1090a-data-science's tags:remove (PI.118). Each proof runs real git: a repository
whose origin is a bare repository beside it. A release is what release writes, an annotated tag
whose message records its job run; a name shaped like a release without that record is a stray.
An archive/ tag records a retirement branches:retire made. Origin goes first and is read back
before anything here is touched; without --yes nothing changes at all.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from gitenv import git

PROOF = (
    "-c",
    "user.name=Proof",
    "-c",
    "user.email=proof@example.invalid",
    "-c",
    "commit.gpgSign=false",
    "-c",
    "tag.gpgSign=false",
)
RELEASE_MESSAGE = "Release assignment-02-v1\n\nCommit: 0123456789abcdef\nJob run: 42"


def _ok(done: subprocess.CompletedProcess[str]) -> None:
    assert done.returncode == 0, done.stderr


def _repository(tmp_path: Path) -> Path:
    """A repository with one commit, whose origin is an empty bare repository."""
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    _ok(git("init", "--bare", "--initial-branch=develop", str(origin)))
    _ok(git("init", "--initial-branch=develop", str(work)))
    _ok(git(*PROOF, "commit", "--allow-empty", "-m", "start", cwd=work))
    _ok(git("remote", "add", "origin", str(origin), cwd=work))
    return work


def _published(work: Path, name: str, *tagging: str) -> None:
    """A tag made here, then pushed to origin by its full ref."""
    _ok(git(*PROOF, "tag", *tagging, name, cwd=work))
    _ok(git("push", "origin", f"refs/tags/{name}", cwd=work))


def _here(work: Path) -> set[str]:
    return set(git("tag", "--list", cwd=work).stdout.split())


def _there(work: Path) -> set[str]:
    listed = git("ls-remote", "--tags", "--refs", "origin", cwd=work).stdout.splitlines()
    return {line.partition("refs/tags/")[2] for line in listed}


def test_without_yes_nothing_changes(tmp_path: Path) -> None:
    """D.347: a dry run says what it would remove, and removes nothing."""
    work = _repository(tmp_path)
    _published(work, "stray")
    from tags_remove import remove_tags

    result = remove_tags(work, ["stray"], yes=False)
    assert result.outcome == "planned", result.message
    assert "stray" in _here(work)
    assert "stray" in _there(work)


def test_a_stray_is_removed_from_origin_then_here(tmp_path: Path) -> None:
    """D.347: a release-shaped name without release's record is a stray, removed from both."""
    work = _repository(tmp_path)
    _published(work, "assignment-02-v1")
    from tags_remove import remove_tags

    result = remove_tags(work, ["assignment-02-v1"], yes=True)
    assert result.outcome == "removed", result.message
    assert "assignment-02-v1" not in _there(work)
    assert "assignment-02-v1" not in _here(work)


def test_a_release_is_refused(tmp_path: Path) -> None:
    """D.347: a tag carrying release's record of its job run is never removed."""
    work = _repository(tmp_path)
    _published(work, "assignment-02-v1", "-a", "-m", RELEASE_MESSAGE)
    from tags_remove import remove_tags

    result = remove_tags(work, ["assignment-02-v1"], yes=True)
    assert result.outcome == "refused"
    assert "ERR_TAGS_REMOVE_RELEASE" in result.message
    assert "assignment-02-v1" in _here(work)
    assert "assignment-02-v1" in _there(work)


def test_an_archive_is_refused(tmp_path: Path) -> None:
    """D.347: an archive/ tag records a retirement, and is never removed."""
    work = _repository(tmp_path)
    _published(work, "archive/feature-x")
    from tags_remove import remove_tags

    result = remove_tags(work, ["archive/feature-x"], yes=True)
    assert result.outcome == "refused"
    assert "ERR_TAGS_REMOVE_ARCHIVE" in result.message
    assert "archive/feature-x" in _here(work)
    assert "archive/feature-x" in _there(work)


def test_an_unreadable_origin_is_refused_and_nothing_is_touched(tmp_path: Path) -> None:
    """D.347: an origin that cannot be read is refused, and the tag here survives."""
    work = _repository(tmp_path)
    _ok(git(*PROOF, "tag", "stray", cwd=work))
    _ok(git("remote", "set-url", "origin", str(tmp_path / "missing.git"), cwd=work))
    from tags_remove import remove_tags

    result = remove_tags(work, ["stray"], yes=True)
    assert result.outcome == "refused"
    assert "ERR_TAGS_REMOVE_ORIGIN_UNREAD" in result.message
    assert "stray" in _here(work)
