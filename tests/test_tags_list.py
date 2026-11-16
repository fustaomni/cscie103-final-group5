# tests/test_tags_list.py
"""tags:list reports every tag here and on origin as data (D.346).

Ported from cs1090a-data-science's tags:list (PI.117: a stray tag nothing could list). Each
proof runs real git: a repository whose origin is a bare repository beside it. ls-remote is
read with --refs, so an annotated tag is listed once and never with its peeled ^{}; an origin
that cannot be read is refused, never reported as an origin holding no tags. Identity and
signing are passed as options, so nothing depends on this machine's git configuration.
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


def test_tags_here_and_on_origin_are_listed_apart(tmp_path: Path) -> None:
    """D.346: a tag only here is not reported on origin; a pushed one is on both."""
    work = _repository(tmp_path)
    _ok(git(*PROOF, "tag", "local-only", cwd=work))
    _ok(git(*PROOF, "tag", "shared", cwd=work))
    _ok(git("push", "origin", "refs/tags/shared", cwd=work))
    from tags_list import list_tags

    result = list_tags(work)
    assert result.outcome == "listed", result.message
    assert result.listing.local == ("local-only", "shared")
    assert result.listing.origin == ("shared",)


def test_an_annotated_tag_on_origin_is_listed_once(tmp_path: Path) -> None:
    """D.346: --refs; an annotated tag is never listed again as its peeled ^{}."""
    work = _repository(tmp_path)
    _ok(git(*PROOF, "tag", "-a", "v1", "-m", "release", cwd=work))
    _ok(git("push", "origin", "refs/tags/v1", cwd=work))
    from tags_list import list_tags

    result = list_tags(work)
    assert result.outcome == "listed", result.message
    assert result.listing.origin == ("v1",)


def test_an_unreadable_origin_is_refused_not_reported_empty(tmp_path: Path) -> None:
    """D.346: an origin that cannot be read is refused, never an origin with no tags."""
    work = _repository(tmp_path)
    _ok(git(*PROOF, "tag", "here", cwd=work))
    _ok(git("remote", "set-url", "origin", str(tmp_path / "missing.git"), cwd=work))
    from tags_list import list_tags

    result = list_tags(work)
    assert result.outcome == "refused"
    assert "ERR_TAGS_LIST_ORIGIN_UNREAD" in result.message
    assert result.evidence.origin_listed is False
