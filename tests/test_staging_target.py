# tests/test_staging_target.py
"""F.254: staging replays the second-run evidence in its own schema, deployed and run like prod."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field

from contract_base import Reading

BUNDLE = Path(__file__).resolve().parent.parent / "databricks.yml"


class _Target(Reading):
    mode: str = ""
    git: dict[str, object] = Field(default_factory=dict)
    workspace: dict[str, object] = Field(default_factory=dict)
    run_as: dict[str, object] = Field(default_factory=dict)
    variables: dict[str, object] = Field(default_factory=dict)


class _Bundle(Reading):
    targets: dict[str, _Target]


def _targets() -> dict[str, _Target]:
    return _Bundle.model_validate(yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))).targets


def test_staging_has_its_own_schema_and_jobs() -> None:
    """Staging's tables and jobs are its own; only the catalog and its groups are shared."""
    targets = _targets()
    staging, prod = targets["staging"].variables, targets["prod"].variables
    assert staging["schema"] == "prosumers_staging_r2_gh"
    assert staging["job_suffix"] == "_staging_gh"
    assert staging["schema"] != prod["schema"]
    assert staging["catalog"] == prod["catalog"]


def test_staging_replays_inside_its_own_schema() -> None:
    """F.271: the replay manifest sits in staging's own schema, so a rename moves it."""
    staging = _targets()["staging"].variables
    expected = f"/Volumes/{staging['catalog']}/{staging['schema']}/raw/replay/manifest.toml"
    assert staging["replay_manifest"] == expected


def test_staging_runs_as_the_ci_principal_from_main() -> None:
    """Staging deploys only main, in production mode, run as the CI principal prod runs as."""
    targets = _targets()
    staging, prod = targets["staging"], targets["prod"]
    assert staging.mode == "production"
    assert staging.git.get("branch") == "main"
    assert staging.run_as == prod.run_as
    assert "${bundle.target}" in str(staging.workspace.get("root_path", ""))
