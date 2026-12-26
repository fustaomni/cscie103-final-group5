# tests/test_release_push_output.py
"""F.268: a refused tag push reports what its pre-push hook said, not git's one line alone.

git hands a pre-push hook's stdout back as the push's own stdout, so release:promote read only
stderr and showed the hook's command line and git's error, never the reason the hook gave.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import release_promote

HOOK_SAID = '{"code": "push_refused", "message": "the hook said why"}'
GIT_SAID = "error: failed to push some refs to 'origin'"


def _refused(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """A push git refused after its pre-push hook printed its reason on stdout."""
    return subprocess.CompletedProcess(
        list(args), 1, stdout=f"{HOOK_SAID}\n", stderr=f"{GIT_SAID}\n"
    )


def _pushed(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """A push origin accepted."""
    return subprocess.CompletedProcess(list(args), 0, stdout="", stderr="")


def test_a_refused_tag_push_reports_what_its_hook_said(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """F.268: the hook's own words and git's error are both in the message."""
    monkeypatch.setattr(release_promote, "git", _refused)
    said = release_promote._push_error(tmp_path, "v31")
    assert said is not None
    assert HOOK_SAID in said, said
    assert GIT_SAID in said, said


def test_a_pushed_tag_reports_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A push origin accepted leaves nothing to report."""
    monkeypatch.setattr(release_promote, "git", _pushed)
    assert release_promote._push_error(tmp_path, "v31") is None
