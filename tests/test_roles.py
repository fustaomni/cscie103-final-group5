# tests/test_roles.py
"""No person is named in a plan or a contract: owners and backups are declared roles (D.539).

ON THE SPINE: roles/v1 is the evidence, runs.roles decides, and check:roles enforces it at
commit, push and CI. A contract names its owner and backup as top-level keys; a plan title
names them as a clause, "(owner: <role>, backup: <role>)". Each proof builds its own
repository, so the real plan and contracts are never edited to make a proof bite.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

import check_all
import check_roles

ROOT = Path(__file__).resolve().parent.parent
ROLES = """\
[[roles]]
id = "data-engineer"
duty = "builds and runs the ingestion layers"

[[roles]]
id = "platform-engineer"
duty = "keeps the governance hub and its gates"
"""
DECLARED = "Bronze lands raw trips (owner: data-engineer, backup: platform-engineer)"


def _repo(tmp_path: Path, *, owner: str = "data-engineer", title: str = DECLARED) -> Path:
    """A repository holding declared roles, one owned contract and one planned step."""
    root = tmp_path / "repo"
    (root / "contracts").mkdir(parents=True)
    (root / "context").mkdir()
    (root / "contracts" / "roles.toml").write_text(ROLES, encoding="utf-8")
    owned = f'owner = "{owner}"\nbackup = "platform-engineer"\n'
    (root / "contracts" / "ingestion.toml").write_text(owned, encoding="utf-8")
    plan = f'[[steps]]\nid = "D.1"\ntitle = "{title}"\nthread = "D"\n'
    (root / "context" / "plan.toml").write_text(plan, encoding="utf-8")
    return root


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out))


def test_a_contract_owner_that_is_not_a_declared_role_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A person's name where a role belongs: the contract names someone, not a duty."""
    root = _repo(tmp_path, owner="phong")
    assert check_roles.main([], root=root) == 2
    message = str(_outcome(capsys)["message"])
    assert "contracts/ingestion.toml names owner 'phong', which is not a declared role" in message


def test_a_plan_title_whose_owner_clause_is_not_a_declared_role_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same rule over the plan: a title's owner clause names a declared role or nothing."""
    root = _repo(tmp_path, title="Bronze lands raw trips (owner: alice)")
    assert check_roles.main([], root=root) == 2
    message = str(_outcome(capsys)["message"])
    assert "D.1 names owner 'alice', which is not a declared role" in message


def test_declared_roles_in_contracts_and_titles_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every owner and backup a declared role: the commit goes ahead, and says what it judged."""
    root = _repo(tmp_path)
    assert check_roles.main([], root=root) == 0
    assert _outcome(capsys)["code"] == "roles_declared"


def test_every_commit_runs_check_roles_without_a_glob() -> None:
    """No glob: the case worth catching is a commit touching something else."""
    hooks = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))
    jobs = hooks["pre-commit"]["jobs"]
    running = [job for job in jobs if job.get("run") == "mise run check:roles"]
    assert len(running) == 1
    assert "glob" not in running[0]


def test_every_push_and_ci_run_check_roles() -> None:
    """The one gate list, so a commit made with --no-verify is still judged before it merges."""
    gates = [gate for gate in check_all.GATES if gate.command == ("mise", "run", "check:roles")]
    assert len(gates) == 1
    assert gates[0].runs_in_hooks
    assert gates[0].runs_in_ci
