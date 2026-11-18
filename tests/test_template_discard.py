# tests/test_template_discard.py
"""An unpublished generated project holding only its generated commit can be discarded (D.63).

Removal is the one irreversible operation in a project's bootstrap, so every refusal is
proven through observe() and the policy alone: no test ever calls main() on anything but
a scratch project in tmp_path, so a rule that is wrong while RED cannot delete anything.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from generated_project import fresh, git

from opa import denials
from template_discard import DiscardRequest, main, observe
from template_identity import MESSAGE as IDENTITY_MESSAGE

ENTRYPOINT = "data.runs.template.discard.deny"
ROOT = Path(__file__).resolve().parent.parent


def _decide(made: DiscardRequest) -> list[str]:
    return denials(ENTRYPOINT, {"template_discard": made.model_dump(mode="json")})


def _refused(made: DiscardRequest, code: str) -> None:
    found = _decide(made)
    assert any(code in denial for denial in found), found


def test_a_directory_that_was_not_generated_is_refused(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    _refused(observe(plain), "ERR_DISCARD_NOT_GENERATED")


def test_a_symlink_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """rmtree refuses a symlinked root; the policy refuses it before rmtree is reached."""
    project = fresh(tmp_path, monkeypatch)
    link = tmp_path / "link"
    link.symlink_to(project)
    _refused(observe(link), "ERR_DISCARD_SYMLINK")


def test_a_published_project_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = fresh(tmp_path, monkeypatch)
    git(project, "remote", "add", "origin", str(tmp_path / "elsewhere.git"))
    _refused(observe(project), "ERR_DISCARD_PUBLISHED")


def test_a_project_with_authored_commits_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Born by template:init it has one commit; a second is somebody's work."""
    project = fresh(tmp_path, monkeypatch)
    git(project, "commit", "-q", "--allow-empty", "-m", "feat: work worth keeping")
    _refused(observe(project), "ERR_DISCARD_AUTHORED")


def test_a_dirty_project_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = fresh(tmp_path, monkeypatch)
    (project / "README.md").write_text("edited\n", encoding="utf-8")
    _refused(observe(project), "ERR_DISCARD_DIRTY")


def test_a_removal_that_does_not_resist_symlink_attacks_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where rmtree.avoids_symlink_attacks is false, nothing is removed (D.63).

    This platform's rmtree resists them, so the fact is set on the contract: the value a
    platform without fd-based rmtree would report, judged by the same policy.
    """
    project = fresh(tmp_path, monkeypatch)
    unsafe = observe(project).model_copy(update={"safe_removal": False})
    _refused(unsafe, "ERR_DISCARD_UNSAFE")


def test_this_repository_is_refused() -> None:
    """Observed and judged only: main() is never pointed at a real directory."""
    _refused(observe(ROOT), "ERR_DISCARD_PROTECTED")


def test_a_fresh_unpublished_project_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = fresh(tmp_path, monkeypatch)
    capsys.readouterr()
    assert main([str(project)]) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["code"] == "project_discarded", outcome
    assert not project.exists()


def _born(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Its whole birth: template:init's commit, then the commit template:identity makes."""
    project = fresh(tmp_path, monkeypatch)
    git(project, "commit", "-q", "--allow-empty", "-m", IDENTITY_MESSAGE)
    return project


def test_a_project_holding_only_its_birth_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.264: generated, then its identity, before any remote, is still only its birth."""
    project = _born(tmp_path, monkeypatch)
    capsys.readouterr()
    assert main([str(project)]) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["code"] == "project_discarded", outcome
    assert not project.exists()


def test_a_birth_followed_by_authored_work_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.264: a birth with anything after it holds somebody's work, so it is kept."""
    project = _born(tmp_path, monkeypatch)
    git(project, "commit", "-q", "--allow-empty", "-m", "feat: work worth keeping")
    _refused(observe(project), "ERR_DISCARD_AUTHORED")
