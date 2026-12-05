# tests/test_release_gate.py
"""Production deploys only from main, and only a commit the quality gate passed (F.137).

deploy.yml stays dispatched by hand (D.523). Its deploy job runs in the production environment,
whose branch policy names main and which alone releases the deploy's client secret; it needs
the gate job, which reads the quality gate's verdict back for the exact commit being deployed.
Each refusal is one way a deploy could ship something other than a gated main commit.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field

from contract_base import Reading
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / ".github" / "workflows" / "deploy.yml"
MAIN = "github.ref == 'refs/heads/main'"
GATE_READS = {"checks": "read", "statuses": "read"}
DEPLOY_GRANTS = {"contents": "read"}
VERDICT_READ = ("check_name=quality%20gate", '"quality gate"', "$SHA", "exit 1")
ENVIRONMENT_ONLY = "${{ secrets.DATABRICKS_CLIENT_SECRET }}"


class _Step(Reading):
    run: str | None = None
    env: dict[str, str] = Field(default_factory=dict)


class _Job(Reading):
    if_: str | None = Field(default=None, alias="if")
    environment: str | None = None
    needs: str | list[str] | None = None
    permissions: dict[str, str] | None = None
    steps: tuple[_Step, ...] = ()


class _Workflow(Reading):
    permissions: dict[str, str] | None = None
    jobs: dict[str, _Job] = Field(default_factory=dict)


def _violations(text: str) -> list[str]:
    """Every way this deploy workflow could ship something other than a gated main commit."""
    workflow = _Workflow.model_validate(yaml.safe_load(text))
    deploy = workflow.jobs.get("deploy", _Job())
    gate = workflow.jobs.get("gate", _Job())
    script = "\n".join(step.run for step in gate.steps if step.run)
    elsewhere = [job for name, job in workflow.jobs.items() if name != "deploy"]
    leaked = any(ENVIRONMENT_ONLY in step.env.values() for job in elsewhere for step in job.steps)
    held = [
        (workflow.permissions == {}, "the workflow grants a default token scope"),
        (deploy.if_ == MAIN, "the deploy job can run off main"),
        (deploy.environment == "production", "the deploy job runs outside production"),
        (deploy.needs == "gate", "the deploy job does not wait for the gate"),
        (deploy.permissions == DEPLOY_GRANTS, "the deploy token is not contents read alone"),
        (gate.permissions == GATE_READS, "the gate token is not checks and statuses read"),
        (all(part in script for part in VERDICT_READ), "the gate does not read the verdict"),
        (not leaked, "the client secret reaches a job outside production"),
    ]
    return [refusal for kept, refusal in held if not kept]


def _committed() -> str:
    """The deploy workflow as committed."""
    assert DEPLOY.is_file(), f"{DEPLOY.relative_to(ROOT)} is not written"
    return DEPLOY.read_text(encoding="utf-8")


BROKEN = (
    (
        "    if: github.ref == 'refs/heads/main'",
        "    if: always()",
        "the deploy job can run off main",
    ),
    (
        "    environment: production",
        "    environment: staging",
        "the deploy job runs outside production",
    ),
    (
        "    needs: gate",
        "    needs: []",
        "the deploy job does not wait for the gate",
    ),
    (
        "            exit 1",
        "            exit 0",
        "the gate does not read the verdict",
    ),
    (
        "      contents: read  #",
        "      contents: write  #",
        "the deploy token is not contents read alone",
    ),
    (
        "      statuses: read",
        "      statuses: none",
        "the gate token is not checks and statuses read",
    ),
    (
        "          SHA: ${{ github.sha }}",
        f"          SHA: ${{{{ github.sha }}}}\n          LEAK: {ENVIRONMENT_ONLY}",
        "the client secret reaches a job outside production",
    ),
)


def test_the_deploy_job_runs_only_from_main_in_production_after_the_gate() -> None:
    """F.137: the committed workflow holds every guard at once."""
    found = _violations(_committed())
    assert found == [], found


def test_a_deploy_workflow_that_can_run_off_main_is_refused() -> None:
    """F.137: each guard taken out, one at a time, is named as the reason it is refused."""
    committed = _committed()
    for before, after, refusal in nonempty(BROKEN):
        assert committed.count(before) == 1, before
        found = _violations(committed.replace(before, after))
        assert refusal in found, (before, found)
