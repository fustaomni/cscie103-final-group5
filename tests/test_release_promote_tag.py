# tests/test_release_promote_tag.py
"""F.225: release:promote names a failed tag push by its own error and pushes a tag origin lacks.

The harness is D.383's own, as test_release_promote's is: a bare origin, a real clone, and the
promotion GitHub's queue performs, injected.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from test_template_release import _git, _Promoter, _released

from command_outcome import CommandOutcome
from release_promote import main

TAG = "v1"


def _release(
    repo: Path, promoter: _Promoter, capsys: pytest.CaptureFixture[str]
) -> tuple[int, CommandOutcome]:
    code = main([TAG], root=repo, promote=promoter)
    return int(code), CommandOutcome.model_validate_json(capsys.readouterr().out)


def _on_origin(origin: Path) -> bool:
    found = ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{TAG}"]
    return subprocess.run(found, cwd=origin, check=False, capture_output=True).returncode == 0


def test_a_failed_push_is_named_by_its_own_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.225: the tag is made, its push fails, and the push's own error is what is reported."""
    origin, repo = _released(tmp_path)
    _git(repo, "config", "remote.origin.pushurl", str(tmp_path / "gone.git"))
    code, outcome = _release(repo, _Promoter(tmp_path, origin), capsys)
    assert code != 0, outcome
    assert outcome.code == "tag_push_failed", outcome
    assert f"git push of {TAG} failed" in outcome.message, outcome
    assert "gone.git" in outcome.message, outcome


def test_a_local_tag_origin_lacks_is_pushed_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.225: a release tag main holds but origin lacks is pushed, with no second promotion."""
    origin, repo = _released(tmp_path)
    _git(repo, "tag", "-a", TAG, "origin/main", "-m", "a release whose push failed")
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 0, outcome
    assert promoter.calls == 0, outcome
    assert _on_origin(origin), outcome


def test_a_held_tag_off_main_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """F.225: a tag on a commit main never held is not a release, so it is never pushed."""
    origin, repo = _released(tmp_path)
    _git(repo, "tag", "-a", TAG, "origin/develop", "-m", "never released")
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_TAG_PUSH_OFF_MAIN" in outcome.message, outcome
    assert promoter.calls == 0, outcome
    assert not _on_origin(origin), outcome
