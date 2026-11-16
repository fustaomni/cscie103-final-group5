# tests/test_deps_merge.py
"""deps:merge merges every open dependency update whose checks are green (D.349).

Ported from cs1090a-recsys's deps:merge (RS.10). Each update is merged through pr:merge, the
hub's checks-verified, queue-merged path; one that is not ready is left open with its reason and
the sweep goes on, so a red check never stops the others. Only Dependabot's pull requests are
swept. An open-update list that cannot be read is refused, never reported as nothing open.
GitHub cannot take part in a proof, so the listing and the merge are injected.
"""

from __future__ import annotations


def _update(number: int, author: str = "app/dependabot") -> dict[str, object]:
    return {
        "number": number,
        "title": f"Bump example from 1.0.{number} to 1.0.{number + 1}",
        "headRefName": f"dependabot/pip/example-1.0.{number + 1}",
        "author": {"login": author},
    }


def test_every_ready_update_merges_and_one_not_ready_is_left_open() -> None:
    """D.349: a raised or a returned refusal leaves that update open, and the sweep goes on."""
    from deps_merge import merge_dependency_updates, updates_from

    updates = updates_from([_update(number) for number in (3, 5, 7, 9)])
    tried: list[int] = []

    def merge(number: int) -> str | None:
        tried.append(number)
        if number == 5:
            raise SystemExit("merge refused: quality gate=FAILURE")
        if number == 7:
            return "[ERR_PR_MERGE_UNCONFIRMED] PR #7 is OPEN after the merge, not MERGED"
        return None

    result = merge_dependency_updates(observe=lambda: updates, merge=merge)
    assert result.outcome == "swept", result.message
    assert tried == [3, 5, 7, 9]
    assert result.evidence.merged == (3, 9)
    assert [left.number for left in result.evidence.left] == [5, 7]
    assert "quality gate=FAILURE" in result.evidence.left[0].reason


def test_only_dependabot_updates_are_swept() -> None:
    """D.349: a person's pull request in the same listing is never touched."""
    from deps_merge import updates_from

    payload = [_update(9), _update(4, author="ltphongssvn"), _update(2)]
    assert [update.number for update in updates_from(payload)] == [2, 9]


def test_an_unreadable_list_is_refused_never_reported_empty() -> None:
    """D.349: a listing that failed is a refusal by its code, and nothing is merged."""
    from deps_merge import merge_dependency_updates

    def merge(number: int) -> str | None:
        raise AssertionError(f"merged #{number} from a listing that was never read")

    result = merge_dependency_updates(observe=lambda: None, merge=merge)
    assert result.outcome == "refused"
    assert "ERR_DEPS_MERGE_LIST_UNREAD" in result.message
