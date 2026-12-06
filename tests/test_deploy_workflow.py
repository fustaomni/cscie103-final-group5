# tests/test_deploy_workflow.py
"""A dispatch-only workflow deploys the prod target from main as the CI principal (D.523).

Production deploys from main, by CI, as a service principal, started by hand; the workflow
grants no default scope, the deploy job holds contents read alone (F.137), and prod runs as the
CI principal and grants no person. These read
the committed workflow through ci:dispatch's model and the bundle through a model of its own.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field

from ci_dispatch import _GateWorkflow
from contract_base import Reading
from nonvacuous import nonempty
from project_identity import load

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / ".github" / "workflows" / "deploy.yml"


class _Target(Reading):
    run_as: dict[str, str] = Field(default_factory=dict)
    permissions: tuple[dict[str, str], ...] = ()


class _Bundle(Reading):
    targets: dict[str, _Target] = Field(default_factory=dict)


def _deploy() -> _GateWorkflow:
    assert DEPLOY.is_file(), f"{DEPLOY.relative_to(ROOT)} is not written"
    return _GateWorkflow.model_validate(yaml.safe_load(DEPLOY.read_text(encoding="utf-8")))


def test_the_deploy_runs_only_by_dispatch_on_main() -> None:
    """Started by hand, never by a push, and only on main, the branch prod deploys from."""
    workflow = _deploy()
    assert isinstance(workflow.on, dict), workflow.on
    assert sorted(workflow.on) == ["workflow_dispatch"], workflow.on
    assert workflow.jobs["deploy"].if_ == "github.ref == 'refs/heads/main'", workflow.jobs


def test_the_deploy_holds_only_contents_read() -> None:
    """No default grant; the deploy job's token reads the repository and writes nothing."""
    workflow = _deploy()
    assert workflow.permissions == {}, workflow.permissions
    grants = workflow.jobs["deploy"].permissions
    assert grants == {"contents": "read"}, grants


def test_the_deploy_validates_strictly_before_it_deploys_prod() -> None:
    """The governed bundle:deploy runs: it validates strictly, plans, then deploys (D.91)."""
    runs = [step.run for step in _deploy().jobs["deploy"].steps if step.run]
    assert any("mise run run bundle:deploy prod" in run for run in runs), runs


def test_prod_runs_as_the_ci_principal_and_grants_no_person() -> None:
    """prod runs as the CI principal, and its permissions name groups, never a user."""
    text = (ROOT / "databricks.yml").read_text(encoding="utf-8")
    prod = _Bundle.model_validate(yaml.safe_load(text)).targets["prod"]
    assert prod.run_as == {"service_principal_name": load(ROOT).ci_client_id}, prod.run_as
    assert all("user_name" not in grant for grant in nonempty(prod.permissions)), prod
