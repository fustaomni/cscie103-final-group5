# tests/test_bootstrap.py
"""bootstrap brings a fresh workspace to deployable in dependency order (D.357).

Ported from cscie103-olap-oltp's bootstrap and bootstrap:catalog. The catalog is a
prerequisite the bundle cannot own (databricks/cli#4842, #4513), and the hub's identity
step grants on it, so the order is catalog, identity, deploy, each once. The catalog is
created with CREATE CATALOG IF NOT EXISTS through a SQL warehouse, never dropped, and only
under a name that is a plain identifier, because an identifier cannot be parameterised.
The workspace and the task runner are injected: no proof reaches the network.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# F.220: a spec naming the GitHub-deployed prod catalog, the shape bootstrap:identity reads.
GH_SPEC = (
    'catalog = "probe_catalog_gh"\nreader_group = "probe_readers_gh"\n'
    'ci_principal = "probe-ci"\nrequired_suffix = "_gh"\n'
)


class _Workspace:
    """A workspace that records every statement and creates what it is asked to."""

    def __init__(self, catalogs: set[str], warehouses: tuple[str, ...]) -> None:
        self._catalogs = set(catalogs)
        self._warehouses = warehouses
        self.statements: list[tuple[str, str]] = []

    def catalogs(self) -> tuple[str, ...]:
        return tuple(sorted(self._catalogs))

    def warehouses(self) -> tuple[str, ...]:
        return self._warehouses

    def execute(self, warehouse: str, statement: str) -> str:
        self.statements.append((warehouse, statement))
        # CREATE CATALOG IF NOT EXISTS <name> ...: the sixth word is the name.
        self._catalogs.add(statement.split()[5])
        return "SUCCEEDED"


def test_an_existing_catalog_is_left_alone() -> None:
    """D.357: a present catalog is reported and no statement is executed."""
    from bootstrap_catalog import reconcile_catalog

    workspace = _Workspace({"proj"}, ("w1",))
    result = reconcile_catalog("proj", workspace)
    assert result.outcome == "present", result.message
    assert workspace.statements == []


def test_an_absent_catalog_is_created_and_read_back() -> None:
    """D.357: one CREATE ... IF NOT EXISTS, and success only once the catalog is listed."""
    from bootstrap_catalog import reconcile_catalog

    workspace = _Workspace(set(), ("w1",))
    result = reconcile_catalog("proj", workspace)
    assert result.outcome == "created", result.message
    assert len(workspace.statements) == 1
    warehouse, statement = workspace.statements[0]
    assert warehouse == "w1"
    assert statement.startswith("CREATE CATALOG IF NOT EXISTS proj ")
    assert "proj" in workspace.catalogs()


def test_a_catalog_name_that_is_not_an_identifier_is_refused() -> None:
    """D.357: nothing that is not a plain identifier reaches a SQL statement."""
    from bootstrap_catalog import reconcile_catalog

    workspace = _Workspace(set(), ("w1",))
    result = reconcile_catalog("proj; DROP CATALOG other", workspace)
    assert result.outcome == "refused"
    assert workspace.statements == []


def test_no_warehouse_is_refused_before_any_statement() -> None:
    """D.357: an absent catalog with no SQL warehouse to create it on is refused."""
    from bootstrap_catalog import reconcile_catalog

    workspace = _Workspace(set(), ())
    result = reconcile_catalog("proj", workspace)
    assert result.outcome == "refused"
    assert workspace.statements == []


def test_bootstrap_runs_catalog_then_identity_then_deploy() -> None:
    """D.357: the catalog first, because identity grants on it; the workload last."""
    from bootstrap import run_bootstrap

    ran: list[str] = []

    def runner(task: str) -> int:
        ran.append(task)
        return 0

    result = run_bootstrap(runner)
    assert result.outcome == "finished", result.message
    assert ran == ["bootstrap:catalog", "bootstrap:identity", "bundle:deploy"]


def test_bootstrap_stops_at_the_first_failed_step() -> None:
    """D.357: a failed step ends the run; nothing after it runs."""
    from bootstrap import run_bootstrap

    ran: list[str] = []

    def runner(task: str) -> int:
        ran.append(task)
        return 1 if task == "bootstrap:identity" else 0

    result = run_bootstrap(runner)
    assert result.outcome == "failed"
    assert ran == ["bootstrap:catalog", "bootstrap:identity"]


def test_the_catalog_a_spec_names_is_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.220: bootstrap:catalog [spec] creates the spec's catalog, never the identity's."""
    import bootstrap_catalog

    spec = tmp_path / "names.toml"
    spec.write_text(GH_SPEC, encoding="utf-8")
    workspace = _Workspace(set(), ("w1",))
    monkeypatch.setattr(bootstrap_catalog, "DatabricksWorkspace", lambda: workspace)
    assert bootstrap_catalog.main([str(spec)]) == 0
    created = bootstrap_catalog.create_statement("probe_catalog_gh")
    assert workspace.statements == [("w1", created)], workspace.statements


def test_a_catalog_without_the_required_suffix_is_refused() -> None:
    """F.220: a suffixed spec's catalog that lacks the suffix reaches no SQL statement."""
    from bootstrap_catalog import reconcile_catalog

    workspace = _Workspace(set(), ("w1",))
    result = reconcile_catalog("probe_catalog", workspace, "_gh")
    assert result.outcome == "refused", result.message
    assert workspace.statements == []
