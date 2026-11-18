# tests/test_template_setup.py
"""A generated project's first setup is recorded by the source (D.487).

mlops-model-lifecycle's first setup through its own run wrapper failed: the recorder imports
pydantic, and a fresh .venv has none until setup fills it. template:setup runs that first
setup inside a run the source records, as worktree:add does (D.12). Every refusal is proven
through observe() and the policy alone; main() runs only on a scratch project in tmp_path.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from generated_project import fresh, git, pushed, run_in, tail
from platformdirs.testing import isolated_dirs
from pydantic import ValidationError

from opa import denials
from template_setup import SetupRequest, main, observe

ENTRYPOINT = "data.runs.template.setup.deny"
ROOT = Path(__file__).resolve().parent.parent


def _refused(made: SetupRequest, code: str) -> None:
    found = denials(ENTRYPOINT, {"template_setup": made.model_dump(mode="json")})
    assert any(code in denial for denial in found), found


def test_the_contract_refuses_a_malformed_request() -> None:
    """The request's schema is the first rule: a wrong contract id and no observations."""
    with pytest.raises(ValidationError):
        SetupRequest.model_validate({"contract": "template-setup/v0", "destination": "x"})


def test_the_policy_refuses_a_destination_not_generated(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    _refused(observe(plain, root=ROOT), "ERR_SETUP_NOT_GENERATED")


def test_the_policy_refuses_a_destination_not_a_repository(tmp_path: Path) -> None:
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / ".copier-answers.yml").write_text("_commit: abc1234\n", encoding="utf-8")
    _refused(observe(generated, root=ROOT), "ERR_SETUP_NOT_A_REPOSITORY")


def test_the_policy_refuses_a_destination_inside_the_source() -> None:
    """Observed and judged only: main() is never pointed at this repository."""
    _refused(observe(ROOT / "tests", root=ROOT), "ERR_SETUP_INSIDE_SOURCE")


def test_the_policy_refuses_a_destination_not_yet_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Setup installs hooks, and publishing refuses installed hooks (D.62): publish first."""
    project = fresh(tmp_path, monkeypatch)
    _refused(observe(project, root=ROOT), "ERR_SETUP_UNPUBLISHED")


def test_the_policy_refuses_a_destination_already_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real hook where core.hooksPath points: this is a first setup, not a repeat one."""
    project = fresh(tmp_path, monkeypatch)
    git(project, "remote", "add", "origin", str(tmp_path / "elsewhere.git"))
    hooks = Path(git(project, "rev-parse", "--git-path", "hooks"))
    hooks = hooks if hooks.is_absolute() else project / hooks
    hooks.mkdir(parents=True, exist_ok=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
    _refused(observe(project, root=ROOT), "ERR_SETUP_ALREADY_SET_UP")


@pytest.mark.integration
def test_after_template_setup_the_projects_own_recorder_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The mlops-model-lifecycle failure, reproduced first, then made impossible."""
    with isolated_dirs(tmp_path / "dirs"):
        project = pushed(tmp_path, monkeypatch)
        # TRUST FOR THIS SCRATCH PATH ONLY, from the environment, never from the project's
        # own config (CVE-2026-35533), as the generated gate grants it.
        monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(project.resolve()))
        before = run_in(project, "mise", "run", "run", "plan:trace")
        assert before.returncode != 0, tail(before)
        capsys.readouterr()
        assert main([str(project)]) == 0
        outcome = json.loads(capsys.readouterr().out)
        assert outcome["code"] == "project_set_up", outcome
        after = run_in(project, "mise", "run", "run", "plan:trace")
        assert after.returncode == 0, tail(after)
