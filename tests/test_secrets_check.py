# tests/test_secrets_check.py
"""secrets:check refuses a deploy.yml secret set on neither level, by name only (F.165).

gh is replaced by a runner the proof scripts, so no proof reaches GitHub. GitHub resolves an
unset secret to an empty string, so a missing one would only fail later inside the deploy job.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import secrets_check
from command_outcome import CommandOutcome

WORKFLOW = (
    "jobs:\n  deploy:\n    steps:\n      - env:\n"
    "          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}\n"
    "          BUNDLE_VAR_owner_email: ${{ secrets.OWNER_EMAIL }}\n"
    "          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
)


def _repo(root: Path) -> Path:
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "deploy.yml").write_text(WORKFLOW, encoding="utf-8")
    return root


def _gh(repository: str, environment: str, code: int = 0) -> secrets_check.Gh:
    def run(args: list[str]) -> tuple[int, str]:
        return code, (environment if "--env" in args else repository)

    return run


def _names(*names: str) -> str:
    return json.dumps([{"name": name} for name in names])


def _main(
    capsys: pytest.CaptureFixture[str], root: Path, gh: secrets_check.Gh
) -> tuple[int, CommandOutcome]:
    code = secrets_check.main([], root=root, gh=gh)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_every_referenced_secret_set_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each name is set on the repository or the production environment; GITHUB_TOKEN is given."""
    gh = _gh(_names("DATABRICKS_CLIENT_SECRET"), _names("OWNER_EMAIL"))
    code, outcome = _main(capsys, _repo(tmp_path), gh)
    assert code == 0, outcome
    assert outcome.code == "secrets_set", outcome


def test_an_unset_referenced_secret_is_refused_by_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A name set on neither level is refused, and the refusal names it."""
    gh = _gh(_names("DATABRICKS_CLIENT_SECRET"), _names())
    code, outcome = _main(capsys, _repo(tmp_path), gh)
    assert code != 0, outcome
    assert "OWNER_EMAIL" in outcome.message, outcome
    assert "DATABRICKS_CLIENT_SECRET" not in outcome.message, outcome


def test_a_listing_that_cannot_be_read_is_refused_not_passed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An answer that is not a listing of names is unreadable evidence, never an empty set."""
    gh = _gh("not json", _names("OWNER_EMAIL"))
    code, outcome = _main(capsys, _repo(tmp_path), gh)
    assert code != 0, outcome
    assert outcome.code == "evidence_unreadable", outcome


def test_a_gh_that_failed_is_refused_not_passed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """gh exiting non-zero (4: not signed in) is unreadable evidence, never an empty listing."""
    gh = _gh(_names(), _names(), code=4)
    code, outcome = _main(capsys, _repo(tmp_path), gh)
    assert code != 0, outcome
    assert outcome.code == "evidence_unreadable", outcome
