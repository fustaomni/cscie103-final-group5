# tests/test_release_promote_tag.py
"""F.225: release:promote names a failed tag push by its own error and pushes a tag origin lacks.

The harness is D.383's own, as test_release_promote's is: a bare origin, a real clone, and the
promotion GitHub's queue performs, injected.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from test_template_release import _commit, _git, _Promoter, _released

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


def _resume(
    repo: Path, promoter: _Promoter, capsys: pytest.CaptureFixture[str]
) -> tuple[int, CommandOutcome, list[str]]:
    """release:promote with its back-merge recorded here rather than sent to GitHub's queue."""
    merged: list[str] = []

    def back_merge(_root: Path, tag: str) -> str | None:
        merged.append(tag)
        return None

    code = main([TAG], root=repo, promote=promoter, back_merge=back_merge)
    return int(code), CommandOutcome.model_validate_json(capsys.readouterr().out), merged


def _landed(tmp_path: Path) -> tuple[Path, Path, _Promoter]:
    """F.275: the queue merged a promotion into main, and the run that asked stopped untagged."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    promoter(repo)
    _git(repo, "fetch", "--quiet", "origin")
    return origin, repo, promoter


def test_a_landed_untagged_promotion_is_tagged_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.275: main holds the promotion and no tag names it: tagged and merged back, once."""
    origin, repo, promoter = _landed(tmp_path)
    code, outcome, merged = _resume(repo, promoter, capsys)
    assert code == 0, outcome
    assert outcome.code == "release_resumed", outcome
    assert promoter.calls == 1, outcome
    assert _on_origin(origin), outcome
    assert merged == [TAG], outcome
    tagged = _git(repo, "rev-parse", f"{TAG}^{{commit}}")
    assert tagged == _git(repo, "rev-parse", "origin/main"), outcome


def test_a_tagged_main_behind_develop_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.275: a main an earlier release tags waits for no tag, so develop must hold it first."""
    origin, repo, promoter = _landed(tmp_path)
    _git(repo, "tag", "-a", "v0", "origin/main", "-m", "an earlier release")
    code, outcome, merged = _resume(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_DEVELOP_BEHIND" in outcome.message, outcome
    assert promoter.calls == 1, outcome
    assert not _on_origin(origin), outcome
    assert merged == [], outcome


def test_a_main_moved_by_no_promotion_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.275: a commit on main that merges nothing from develop is never tagged as a release."""
    origin, repo = _released(tmp_path)
    _git(repo, "switch", "--quiet", "main")
    _commit(repo, "hotfix")
    _git(repo, "push", "--quiet", "origin", "main")
    _git(repo, "switch", "--quiet", "develop")
    promoter = _Promoter(tmp_path, origin)
    code, outcome, merged = _resume(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_DEVELOP_BEHIND" in outcome.message, outcome
    assert promoter.calls == 0, outcome
    assert not _on_origin(origin), outcome
    assert merged == [], outcome


def test_a_develop_that_holds_main_is_promoted_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.275: once develop holds the untagged main, its new work is promoted before the tag."""
    _origin, repo, promoter = _landed(tmp_path)
    _git(repo, "merge", "--quiet", "--no-ff", "-m", "back-merge", "origin/main")
    _commit(repo, "third")
    _git(repo, "push", "--quiet", "origin", "develop")
    code, outcome, merged = _resume(repo, promoter, capsys)
    assert code == 0, outcome
    assert outcome.code == "release_promoted", outcome
    assert promoter.calls == 2, outcome
    assert merged == [TAG], outcome
