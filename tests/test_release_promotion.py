# tests/test_release_promotion.py
"""The promotion waits on its own pull request, named by number (D.384).

promote_develop_to_main opens or finds the develop-to-main pull request and then waits for it
through merge_when_green. Called with no number, merge_when_green waits on the pull request of
whatever branch is checked out: the promotion inside release, on develop, but nothing at all from
a worktree, which is how the first template release stopped. These script git and gh and record
what merge_when_green is given.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

import release


def _script(monkeypatch: pytest.MonkeyPatch, listings: Iterator[str]) -> list[int | None]:
    """git counts 324 commits behind, then 0; gh lists the given numbers; waits recorded."""
    counts = iter(["324", "0"])

    def git(*args: str) -> str:
        return next(counts) if args[0] == "rev-list" else ""

    def run(*args: str) -> str:
        return next(listings) if "list" in args else ""

    waited: list[int | None] = []

    def wait(number: int | None = None) -> None:
        waited.append(number)

    monkeypatch.setattr(release, "_git", git)
    monkeypatch.setattr(release, "_run", run)
    monkeypatch.setattr(release, "merge_when_green", wait)
    return waited


def test_the_promotion_waits_on_its_own_pull_request_by_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An open promotion pull request is waited on by its number, not the current branch."""
    waited = _script(monkeypatch, iter(["296\n"]))
    release.promote_develop_to_main()
    assert waited == [296], waited


def test_a_promotion_it_opens_is_waited_on_by_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pull request the promotion opens is read back, and waited on by its number."""
    waited = _script(monkeypatch, iter(["", "297\n"]))
    release.promote_develop_to_main()
    assert waited == [297], waited
