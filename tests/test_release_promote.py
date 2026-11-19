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
from pathlib import Path
from types import ModuleType

import pytest
from test_template_release import _commit, _git, _Promoter, _released

from command_outcome import CommandOutcome

TAG = "v1"


def _module() -> ModuleType:
    found = importlib.util.find_spec("release_promote")
    assert found is not None, "scripts/release_promote.py is not built"
    return importlib.import_module("release_promote")


def _release(
    repo: Path, promoter: _Promoter, capsys: pytest.CaptureFixture[str], tag: str = TAG
) -> tuple[int, CommandOutcome]:
    code = _module().main([tag], root=repo, promote=promoter)
    return int(code), CommandOutcome.model_validate_json(capsys.readouterr().out)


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
