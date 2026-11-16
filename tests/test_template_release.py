# tests/test_template_release.py
"""A template release promotes develop to main as a release does and tags it (D.383).

Siblings adopt the template at a pinned commit (D.321), and main is what releases promote. By
the rule release.py records, main moves only as part of a release, so a template release is one:
it refuses a tag outside the template-vN series, a tag that exists, a dirty tree, or a develop
that lacks main, all before main moves; then promotes and tags the promoted main. These run a
bare origin and a real clone; the promotion GitHub's queue performs is injected, as the --no-ff
merge of develop into main that a merged promotion makes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import template_release
from command_outcome import CommandOutcome

TAG = "template-v1"
PROMOTION = "promote develop to main"


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _identify(repo: Path) -> None:
    _git(repo, "config", "user.name", "proof")
    _git(repo, "config", "user.email", "proof")
    _git(repo, "config", "commit.gpgsign", "false")


def _commit(repo: Path, name: str) -> None:
    (repo / f"{name}.txt").write_text(f"{name}\n", encoding="utf-8")
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "-m", name)


def _released(tmp_path: Path) -> tuple[Path, Path]:
    """An origin with main one commit behind develop, and a clean clone on develop."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "--initial-branch", "main", str(origin))
    repo = tmp_path / "repo"
    _git(tmp_path, "clone", "--quiet", str(origin), str(repo))
    _identify(repo)
    _commit(repo, "first")
    _git(repo, "push", "--quiet", "origin", "main")
    _git(repo, "switch", "--quiet", "-c", "develop")
    _commit(repo, "second")
    _git(repo, "push", "--quiet", "--set-upstream", "origin", "develop")
    return origin, repo


class _Promoter:
    """What a merged promotion pull request does to origin: develop merged into main, --no-ff."""

    def __init__(self, tmp_path: Path, origin: Path) -> None:
        self.tmp_path = tmp_path
        self.origin = origin
        self.calls = 0

    def __call__(self, root: Path) -> None:
        self.calls += 1
        clone = self.tmp_path / f"promotion-{self.calls}"
        source = str(self.origin)
        _git(self.tmp_path, "clone", "--quiet", "--branch", "main", source, str(clone))
        _identify(clone)
        _git(clone, "merge", "--quiet", "--no-ff", "-m", PROMOTION, "origin/develop")
        _git(clone, "push", "--quiet", "origin", "main")


def _release(
    repo: Path, promoter: _Promoter, capsys: pytest.CaptureFixture[str], tag: str = TAG
) -> tuple[int, CommandOutcome]:
    code = template_release.main([tag], root=repo, promote=promoter)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_template_release_tags_the_promoted_main(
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


def test_a_tag_outside_the_template_series_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Template releases are named template-vN, so no coursework tag can be taken for one."""
    origin, repo = _released(tmp_path)
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys, tag="v1")
    assert code == 2, outcome
    assert "ERR_TEMPLATE_RELEASE_TAG_UNSERIES" in outcome.message, outcome
    assert promoter.calls == 0, outcome


def test_an_existing_tag_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Releases are immutable: a template version, once tagged, is never moved."""
    origin, repo = _released(tmp_path)
    _git(repo, "tag", "-a", TAG, "-m", "an earlier release")
    _git(repo, "push", "--quiet", "origin", TAG)
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_TEMPLATE_RELEASE_TAG_EXISTS" in outcome.message, outcome
    assert promoter.calls == 0, outcome


def test_a_dirty_tree_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A release from uncommitted work could not be reproduced from its tag."""
    origin, repo = _released(tmp_path)
    (repo / "second.txt").write_text("edited, not committed\n", encoding="utf-8")
    promoter = _Promoter(tmp_path, origin)
    code, outcome = _release(repo, promoter, capsys)
    assert code == 2, outcome
    assert "ERR_TEMPLATE_RELEASE_DIRTY" in outcome.message, outcome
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
    assert "ERR_TEMPLATE_RELEASE_DEVELOP_BEHIND" in outcome.message, outcome
    assert promoter.calls == 0, outcome
