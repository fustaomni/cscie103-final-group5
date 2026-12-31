# tests/test_release_promote.py
"""release:promote promotes develop to main as a release does and tags it vN (D.521).

A generated project deploys production from main (D.523), and release:template tags a template
version, template-vN, which a project is not. release:promote keeps every refusal and the
promotion release:template makes, and tags the promoted main vN. The harness is D.383's own: a
bare origin, a real clone, and the promotion GitHub's queue performs, injected.
"""

from __future__ import annotations

import importlib
import importlib.util
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from test_template_release import _commit, _git, _identify, _Promoter, _released

from command_outcome import CommandOutcome

TAG = "v1"


def _module() -> ModuleType:
    found = importlib.util.find_spec("release_promote")
    assert found is not None, "scripts/release_promote.py is not built"
    return importlib.import_module("release_promote")


def _merged_back(root: Path, tag: str) -> str | None:
    """A back-merge that succeeds without touching origin, for the proofs that do not judge it."""
    return None


def _release(
    repo: Path,
    promoter: _Promoter,
    capsys: pytest.CaptureFixture[str],
    tag: str = TAG,
    back_merge: Callable[[Path, str], str | None] | None = None,
) -> tuple[int, CommandOutcome]:
    merged = back_merge or _merged_back
    code = _module().main([tag], root=repo, promote=promoter, back_merge=merged)
    return int(code), CommandOutcome.model_validate_json(capsys.readouterr().out)


class _DevelopMoves(_Promoter):
    """The queue promotes develop, then another merge lands on develop before the read-back."""

    def __call__(self, root: Path) -> None:
        super().__call__(root)
        origin = _git(root, "remote", "get-url", "origin").strip()
        mover = self.tmp_path / "late-merge"
        _git(self.tmp_path, "clone", "--quiet", "--branch", "develop", origin, str(mover))
        (mover / "late.txt").write_text("merged after the promotion\n", encoding="utf-8")
        _git(mover, "add", "late.txt")
        who = ("-c", "user.name=late", "-c", "user.email=late@example.invalid")
        _git(mover, *who, "commit", "--quiet", "-m", "a merge that lands after the promotion")
        _git(mover, "push", "--quiet", "origin", "develop")


class _NeverMerges(_Promoter):
    """A queue that never merges the promotion: main gains nothing."""

    def __call__(self, root: Path) -> None:
        self.calls += 1


def test_develop_moving_during_the_promotion_does_not_fail_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.263: main is judged by the develop commit promoted, not by a develop that moved since."""
    origin, repo = _released(tmp_path)
    code, outcome = _release(repo, _DevelopMoves(tmp_path, origin), capsys)
    assert code == 0, outcome
    assert outcome.code == "release_promoted", outcome
    assert TAG in _git(repo, "ls-remote", "--tags", "origin"), outcome


def test_main_lacking_the_promoted_commit_still_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.263: a promotion that never reached main is still refused, and nothing is tagged."""
    origin, repo = _released(tmp_path)
    code, outcome = _release(repo, _NeverMerges(tmp_path, origin), capsys)
    assert code != 0, outcome
    assert TAG not in _git(repo, "ls-remote", "--tags", "origin"), outcome


def test_release_counts_what_main_lacks_of_the_promoted_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.263: release.py's read-back counts the commit it promoted, never origin/develop."""
    import release

    seen: list[tuple[str, ...]] = []

    def counted(*args: str) -> str:
        seen.append(args)
        return "0\n"

    monkeypatch.setattr(release, "_git", counted)
    assert release.unpromoted("0123abc") == "0"
    assert seen == [("rev-list", "--count", "--end-of-options", "origin/main..0123abc")], seen


def test_a_release_tags_the_promoted_main(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The tag lands on origin, on a main that now contains everything develop held."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 0, outcome
    assert promoter.calls == 1, outcome
    _git(repo, "fetch", "--quiet", "origin", "--tags")
    tagged = f"{TAG}^{{commit}}"
    held = ["git", "merge-base", "--is-ancestor", "origin/develop", tagged]
    assert subprocess.run(held, cwd=repo, check=False).returncode == 0, outcome
    assert _git(repo, "rev-parse", tagged) == _git(repo, "rev-parse", "origin/main")


def test_a_tag_outside_the_project_series_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A project release is vN, so a template version cannot be taken for one."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys, tag="template-v1")
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_TAG_UNSERIES" in outcome.message, outcome
    assert promoter.calls == 0, outcome


def test_an_existing_tag_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Releases are immutable: a version, once tagged, is never moved."""
    origin, repo = _released(tmp_path)
    _git(repo, "tag", "-a", TAG, "-m", "an earlier release")
    _git(repo, "push", "--quiet", "origin", TAG)
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_TAG_EXISTS" in outcome.message, outcome
    assert promoter.calls == 0, outcome


def test_a_dirty_tree_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A release from uncommitted work could not be reproduced from its tag."""
    origin, repo = _released(tmp_path)
    (repo / "second.txt").write_text("edited, not committed\\n", encoding="utf-8")
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_DIRTY" in outcome.message, outcome
    assert promoter.calls == 0, outcome


def test_a_develop_that_lacks_main_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """main requires a promotion to be current with it, so a back-merge comes first."""
    origin, repo = _released(tmp_path)
    _git(repo, "switch", "--quiet", "main")
    _commit(repo, "only-on-main")
    _git(repo, "push", "--quiet", "origin", "main")
    _git(repo, "switch", "--quiet", "develop")
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_DEVELOP_BEHIND" in outcome.message, outcome
    assert promoter.calls == 0, outcome


class _BackMerger:
    """What the queued back-merge pull request does to origin: main merged into develop."""

    def __init__(self, tmp_path: Path, origin: Path, fails: str | None = None) -> None:
        self.tmp_path = tmp_path
        self.origin = origin
        self.fails = fails
        self.calls = 0

    def __call__(self, root: Path, tag: str) -> str | None:
        self.calls += 1
        if self.fails is not None:
            return self.fails
        clone = self.tmp_path / f"back-merge-{self.calls}"
        source = str(self.origin)
        _git(self.tmp_path, "clone", "--quiet", "--branch", "develop", source, str(clone))
        _identify(clone)
        _git(clone, "merge", "--quiet", "--no-ff", "-m", f"back-merge {tag}", "origin/main")
        _git(clone, "push", "--quiet", "origin", "develop")
        return None


def test_a_release_merges_main_back_into_develop(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.229: once vN is pushed, develop holds main again, so the next promotion is current."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    merger = _BackMerger(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys, back_merge=merger)
    assert code == 0, outcome
    assert merger.calls == 1, outcome
    _git(repo, "fetch", "--quiet", "origin")
    held = ["git", "merge-base", "--is-ancestor", "origin/main", "origin/develop"]
    assert subprocess.run(held, cwd=repo, check=False).returncode == 0, outcome


def test_a_failed_back_merge_is_named_and_the_release_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.229: a back-merge that fails is named by its own words, and the pushed tag stays."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    merger = _BackMerger(tmp_path, origin, fails="the queue refused the pull request")
    code, outcome = _release(repo, promoter, capsys, back_merge=merger)
    assert code != 0, outcome
    assert "the queue refused the pull request" in outcome.model_dump_json(), outcome
    assert _git(repo, "ls-remote", "--tags", "origin", f"refs/tags/{TAG}"), outcome


def test_a_tagged_release_whose_back_merge_never_landed_is_back_merged_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.283: v1 is pushed but its back-merge never landed; the next run merges it back."""
    origin, repo = _released(tmp_path)
    code, outcome = _release(repo, _Promoter(tmp_path, origin), capsys)
    assert code == 0, outcome
    _git(repo, "fetch", "--quiet", "origin")
    held = ["git", "merge-base", "--is-ancestor", "origin/main", "origin/develop"]
    assert subprocess.run(held, cwd=repo, check=False).returncode != 0, outcome
    promoter = _Promoter(tmp_path, origin)
    merger = _BackMerger(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys, tag="v2", back_merge=merger)
    assert code == 0, outcome
    assert outcome.code == "release_back_merged", outcome
    assert merger.calls == 1, outcome
    assert promoter.calls == 0, outcome
    assert not _git(repo, "ls-remote", "--tags", "origin", "refs/tags/v2"), outcome
    _git(repo, "fetch", "--quiet", "origin")
    assert subprocess.run(held, cwd=repo, check=False).returncode == 0, outcome


def test_a_main_no_release_tags_still_takes_the_ordinary_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.283: a main moved by no tagged promotion is refused as behind, never merged back."""
    origin, repo = _released(tmp_path)
    _git(repo, "switch", "--quiet", "main")
    _commit(repo, "only-on-main")
    _git(repo, "push", "--quiet", "origin", "main")
    _git(repo, "switch", "--quiet", "develop")
    promoter = _Promoter(tmp_path, origin)
    merger = _BackMerger(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys, back_merge=merger)
    assert code == 2, outcome
    assert "ERR_RELEASE_PROMOTE_DEVELOP_BEHIND" in outcome.message, outcome
    assert merger.calls == 0, outcome
