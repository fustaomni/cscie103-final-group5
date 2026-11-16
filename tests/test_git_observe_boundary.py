# tests/test_git_observe_boundary.py
"""A discovery git stops at a filesystem boundary is not a repository (D.382).

git reports a directory outside any repository in two lines: not a git repository, then,
when the search reached a mount, stopping at filesystem boundary. On FAS OnDemand /tmp is its
own filesystem, and the detail git_observe keeps is the second line, so the condition every
caller resolves from itself was raised instead.
"""

from __future__ import annotations

from git_observe import GitObservationFailure, not_a_repository

BOUNDARY = "exit 128: Stopping at filesystem boundary (GIT_DISCOVERY_ACROSS_FILESYSTEM not set)."
NO_REPOSITORY = "exit 128: fatal: not a git repository (or any of the parent directories): .git"


def _failure(detail: str) -> GitObservationFailure:
    return GitObservationFailure(
        kind="failure", argv=("git", "worktree", "list"), reason="exited", detail=detail
    )


def test_a_discovery_stopped_at_a_filesystem_boundary_is_not_a_repository() -> None:
    """The boundary line names the same condition: no repository on this filesystem."""
    assert not_a_repository(_failure(BOUNDARY))


def test_git_detail_naming_no_repository_still_is_one() -> None:
    """The first line keeps meaning what it meant."""
    assert not_a_repository(_failure(NO_REPOSITORY))
