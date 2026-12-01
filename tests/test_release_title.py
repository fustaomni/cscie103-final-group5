# tests/test_release_title.py
"""D.548: the release promotion's merge commit carries no paragraph git reads as a trailer.

GitHub writes a merge commit whose last paragraph is the pull request's title, so the title
release opens its promotion with is judged by commit:message as that commit would be.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path

import pytest

MERGE = "Merge pull request #1 from fustaomni/develop\n\n{title}\n"


def test_the_promotion_merge_message_carries_no_trailer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.548: the merge message GitHub writes for the promotion passes commit:message."""
    title = getattr(importlib.import_module("release"), "PROMOTION_TITLE", None)
    assert isinstance(title, str), "release.PROMOTION_TITLE"
    message = tmp_path / "MERGE_MSG"
    message.write_text(MERGE.format(title=title), encoding="utf-8")
    judge: Callable[..., int] = importlib.import_module("commit_message").main
    code = judge([str(message)])
    out = capsys.readouterr().out
    assert code == 0, out
