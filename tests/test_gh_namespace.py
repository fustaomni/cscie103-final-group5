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


# F.219: THE PROD TARGET LIVES IN ITS OWN _gh CATALOG, AND EVERY NAME IT GIVES ENDS IN _gh.
# The team's hand-built pipeline shares the workspace and the identity's catalog; the three
# groups reach every task as job parameters, pushed down to each wheel task.
GH_SUFFIX = "_gh"
GH_GROUPS = ("harju_group", "other_group", "operators_group")
GH_NAMES = ("catalog", "schema", "reader_principal", *GH_GROUPS)


def _mapping(value: object, where: str) -> dict[str, object]:
    assert isinstance(value, dict), where
    return {str(key): item for key, item in value.items()}


def _yaml(path: str) -> dict[str, object]:
    import yaml

    return _mapping(yaml.safe_load((ROOT / path).read_text(encoding="utf-8")), path)


def _prod_variables() -> dict[str, object]:
    targets = _mapping(_yaml("databricks.yml")["targets"], "targets")
    return _mapping(_mapping(targets["prod"], "prod")["variables"], "prod variables")


def _unsuffixed(variables: dict[str, object]) -> list[str]:
    """The prod names that could meet the hand-built pipeline: each one without the suffix."""
    return [key for key in GH_NAMES if not str(variables.get(key, "")).endswith(GH_SUFFIX)]


def _job_parameters() -> dict[str, object]:
    resources = _mapping(_yaml("resources/daily_job.yml")["resources"], "resources")
    for job in _mapping(resources["jobs"], "jobs").values():
        declared = _mapping(job, "job").get("parameters")
        if isinstance(declared, list):
            entries = [_mapping(one, "parameter") for one in declared]
            return {str(entry["name"]): entry.get("default") for entry in entries}
    raise AssertionError("the daily job declares no parameters")


def test_prod_deploys_to_its_own_catalog() -> None:
    """F.219: prod never deploys into the catalog the team's pipeline lives in."""
    shared = load(ROOT).catalog
    assert _prod_variables()["catalog"] == f"{shared}{GH_SUFFIX}", "prod would share the catalog"


def test_every_prod_name_carries_the_gh_suffix() -> None:
    """F.219: the catalog, schema, reader principal and the three groups all end in _gh."""
    prod = _prod_variables()
    assert _unsuffixed(prod) == []
    assert prod["job_suffix"] == GH_SUFFIX


def test_a_prod_group_without_the_suffix_is_refused() -> None:
    """F.219: a prod group named like the team's own is named as the one that would collide."""
    drifted = {**_prod_variables(), "operators_group": "pipeline_operators"}
    assert _unsuffixed(drifted) == ["operators_group"]


def test_every_task_receives_the_prod_groups() -> None:
    """F.219: the daily job passes the three groups as job parameters, which every task reads."""
    from prosumers_pipeline.runtime import settings

    given = _job_parameters()
    assert given.get("harju_group") == "${var.harju_group}"
    assert given.get("other_group") == "${var.other_group}"
    assert given.get("operators_group") == "${var.operators_group}"
    known = settings(
        ["--catalog", "c", "--schema", "s", "--operators_group", "pipeline_operators_gh"]
    )
    assert known.groups.operators == "pipeline_operators_gh"
