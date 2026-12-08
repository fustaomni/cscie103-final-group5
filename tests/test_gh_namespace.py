# tests/test_gh_namespace.py
"""The group's production namespace is its own (F.178).

The prod target resolves to the schema prosumers_gh and _gh-suffixed jobs, runs as the CI service
principal, and a schema workspace:inventory lists under another owner is refused, because Unity
Catalog makes a schema's creator its owner: one this bundle created is owned by the principal.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import bundle_repair
import environment_portability
import evidence_record
from environment_portability import BUNDLE, ENVIRONMENTS, ListedSchema
from project_identity import load

ROOT = Path(__file__).resolve().parent.parent
PROD = (
    'contract = "environments/v1"\n\n[[targets]]\ntarget = "prod"\n'
    'catalog = "${var.catalog}"\nschema_prefix = ""\nidentity = "the CI service principal"\n'
)
BUNDLED = (
    "targets:\n  prod:\n    run_as:\n      service_principal_name: sp-ci\n"
    "variables:\n  schema:\n    default: prosumers\n"
)


def _repo(root: Path) -> Path:
    (root / "resources").mkdir(parents=True)
    (root / "contracts").mkdir()
    (root / ENVIRONMENTS).write_text(PROD, encoding="utf-8")
    (root / BUNDLE).write_text(BUNDLED, encoding="utf-8")
    schema = 'resources:\n  schemas:\n    prosumers:\n      catalog_name: "${var.catalog}"\n'
    (root / "resources" / "unity_catalog.yml").write_text(schema, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str], owner: str) -> tuple[int, str]:
    listed = (ListedSchema(full_name="cscie103_final_group5.prosumers", owner=owner),)
    code = environment_portability.main(root=root, listed=lambda: listed)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_prod_deploys_only_the_gh_schema_and_jobs() -> None:
    """The committed prod target resolves to prosumers_gh and every job name ends in _gh."""
    prod = environment_portability.observe().resolved["prod"]
    assert prod.schema_name == "prosumers_gh", prod
    assert set(prod.jobs) == {"prosumers-arrival_gh", "prosumers-daily_gh"}, prod.jobs


def test_a_teammate_schema_from_the_inventory_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A listed schema the target deploys into, owned by anyone but its principal, is refused."""
    code, said = _gated(_repo(tmp_path / "ours"), capsys, "sp-ci")
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "theirs"), capsys, "teammate@example.invalid")
    assert code != 0, said
    assert "deploys schema prosumers, which the bundle did not create" in said, said


def test_prod_runs_as_the_ci_service_principal_never_a_person() -> None:
    """The committed prod target runs as the identity's CI principal, never an email."""
    prod = environment_portability.observe().resolved["prod"]
    assert prod.run_as == load(ROOT).ci_client_id, prod
    assert "@" not in prod.run_as, prod


def test_every_prod_job_lookup_uses_the_name_prod_deploys() -> None:
    """bundle:repair and evidence:record judge runs of the _gh job prod deploys, never the stem."""
    assert bundle_repair.JOB == "prosumers-daily_gh", bundle_repair.JOB
    assert evidence_record.JOB == "prosumers-daily_gh", evidence_record.JOB
