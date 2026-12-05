# tests/test_environment_portability.py
"""Every environment the bundle deploys to is declared (F.22, INT-006).

REAL OPA JUDGES EVERY PROOF: environment-portability/v1 validates the observation and
runs.environment_portability decides, so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import environment_portability
from environment_portability import Portability, ResourceValue, Target

DEV = Target(target="dev", catalog="${var.catalog}", schema_prefix="dev_", identity="the developer")
CATALOG = ResourceValue(
    file="resources/unity_catalog.yml",
    key="catalog_name",
    value="${var.catalog}",
)


def _judged(
    *,
    targets: tuple[str, ...] = ("dev",),
    values: tuple[ResourceValue, ...] = (CATALOG,),
) -> tuple[str, str]:
    observed = Portability(declared=(DEV,), bundle_targets=targets, values=values)
    decision, said = environment_portability.judge(observed)
    return decision.action, said


def test_a_bundle_on_its_declared_variables_proceeds() -> None:
    """F.22: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_resource_naming_an_undeclared_catalog_is_refused() -> None:
    """F.22: a catalog written as a literal escapes the declared environments."""
    literal = CATALOG.model_copy(update={"value": "main"})
    action, said = _judged(values=(literal,))
    assert action != "proceed"
    assert "names catalog main outside the declared catalog variable" in said


def test_a_hardcoded_workspace_host_is_refused() -> None:
    """F.22: a resource that pins a workspace URL cannot deploy anywhere else."""
    host = ResourceValue(
        file="resources/daily_job.yml", key="url", value="https://dbc-1.cloud.databricks.com"
    )
    action, said = _judged(values=(CATALOG, host))
    assert action != "proceed"
    assert "hardcodes the workspace host https://dbc-1.cloud.databricks.com" in said


def test_every_target_declares_its_catalog_and_identity() -> None:
    """F.22: a target the bundle deploys to must be declared with its catalog and identity."""
    action, said = _judged(targets=("dev", "staging"))
    assert action != "proceed"
    assert "target staging is deployed to" in said


def test_the_committed_bundle_is_portable() -> None:
    """F.22: every committed target is declared and no resource hardcodes its environment."""
    observed = environment_portability.observe()
    assert observed.values, "no resource value was read, so nothing was judged"
    decision, said = environment_portability.judge(observed)
    assert decision.action == "proceed", said
