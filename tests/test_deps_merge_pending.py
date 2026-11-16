# tests/test_deps_merge_pending.py
"""deps:merge leaves an update whose gate is still running open, as pending, and goes on (D.349).

D.364 made a gate still running at pr's ceiling end pr:merge's wait as ChecksPendingError, not a
SystemExit. The sweep stops for neither: that update is left open with a reason that says
pending, apart from a failure, and every later update is still visited.
"""

from __future__ import annotations

from deps_merge import DEPENDENCY_AUTHOR, Update, merge_dependency_updates
from pr import ChecksPendingError


def _update(number: int) -> Update:
    author = {"login": DEPENDENCY_AUTHOR}
    return Update.model_validate({"number": number, "title": f"bump {number}", "author": author})


def test_an_update_still_pending_is_left_open_and_the_sweep_goes_on() -> None:
    """D.349 after D.364: #1's gate is still running at the ceiling; #2 merges regardless."""

    def merge(number: int) -> str | None:
        if number == 1:
            raise ChecksPendingError(("quality gate",), 1800)
        return None

    updates = (_update(1), _update(2))
    result = merge_dependency_updates(observe=lambda: updates, merge=merge)
    assert result.evidence.merged == (2,)
    assert [left.number for left in result.evidence.left] == [1]
    assert result.evidence.left[0].reason.startswith("pending:"), result.evidence.left[0]
