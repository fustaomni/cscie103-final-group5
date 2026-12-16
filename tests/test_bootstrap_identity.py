# tests/test_bootstrap_identity.py
"""bootstrap:identity provisions from names and reports the client id it creates (D.502).

A project generated from the template cannot take its identity: template:identity needs
ci_client_id, the CI principal's applicationId, which exists only after this task creates the
principal, while the task read the full identity first and reported only the SCIM id.

THE PLATFORM IS AN IN-MEMORY FAKE AT THE CLI BOUNDARY. cli and call are the only functions this
module reaches Databricks through (D.454), and the platform is stateful: a principal created by
one call must be found by the next read, so a fake, not a mock, stands in for it.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from pydantic import BaseModel, JsonValue

import bootstrap_identity
from project_identity import ProjectIdentity, load

REPO = Path(__file__).resolve().parent.parent
# GENERATED, NOT WRITTEN: a literal id of repeated digits reads as a card number to the pii
# gate, and findings are eliminated at source. uuid5 is deterministic, so every run agrees.
CREATED_CLIENT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "bootstrap-identity/created"))
DECLARED_CLIENT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "bootstrap-identity/declared"))
SPEC = 'catalog = "probe_catalog"\nreader_group = "probe_readers"\nci_principal = "probe-ci"\n'
PERMISSIONS = "/api/2.1/unity-catalog/permissions/catalog/"
# F.235: the warehouse the prod target declares, standing in for BUNDLE_VAR_warehouse_id.
WAREHOUSE = "probe-warehouse"


class FakeDatabricks:
    """Groups, principals, workspace assignments, memberships and grants, held in memory."""

    def __init__(self, principals: dict[str, str] | None = None) -> None:
        self.groups: dict[str, str] = {}
        self.principals: dict[str, str] = dict(principals or {})
        self.assigned: set[str] = set()
        self.members: dict[str, set[str]] = {}
        self.grants: dict[str, dict[str, set[str]]] = {}
        self.created: list[str] = []
        self.entitlements: dict[str, set[str]] = {}
        self.warehouse_users: dict[str, set[str]] = {}

    def _read(self, endpoint: str) -> object:
        if endpoint == bootstrap_identity.GROUPS_ENDPOINT:
            return {"Resources": [{"id": i, "displayName": n} for n, i in self.groups.items()]}
        if endpoint == bootstrap_identity.SPS_ENDPOINT:
            listed = self.principals.items()
            rows = [{"id": f"sp-{n}", "displayName": n, "applicationId": a} for n, a in listed]
            return {"Resources": rows}
        if endpoint == bootstrap_identity.WORKSPACE_SPS_ENDPOINT:
            return {"Resources": [{"id": f"ws-{n}", "displayName": n} for n in self.assigned]}
        if endpoint.startswith(bootstrap_identity.GROUPS_ENDPOINT + "/"):
            group = next(n for n, i in self.groups.items() if endpoint.endswith("/" + i))
            return {"members": [{"display": m} for m in sorted(self.members.get(group, set()))]}
        if endpoint.startswith(PERMISSIONS):
            held = self.grants.get(endpoint.removeprefix(PERMISSIONS), {})
            assignments: list[dict[str, object]] = [
                {"principal": p, "privileges": sorted(v)} for p, v in held.items()
            ]
            return {"privilege_assignments": assignments}
        if endpoint.startswith(bootstrap_identity.WORKSPACE_SPS_ENDPOINT + "/"):
            entitled = sorted(self.entitlements.get(endpoint.rsplit("/ws-", 1)[1], set()))
            return {"entitlements": [{"value": e} for e in entitled]}
        if endpoint.startswith(bootstrap_identity.WAREHOUSE_PERMISSIONS_ENDPOINT + "/"):
            users = sorted(self.warehouse_users.get(endpoint.rsplit("/", 1)[1], set()))
            using = [{"permission_level": "CAN_USE"}]
            acl = [{"service_principal_name": a, "all_permissions": using} for a in users]
            return {"access_control_list": acl}
        raise AssertionError(f"the fake platform has no answer for {endpoint}")

    def cli[M: BaseModel](self, model: type[M], *args: str, cwd: Path | None = None) -> M:
        del cwd
        return model.model_validate_json(json.dumps(self._read(args[2])))

    def call(self, *args: str) -> None:
        verb, endpoint, body = args[1], args[2], json.loads(args[4])
        if verb == "post" and endpoint == bootstrap_identity.GROUPS_ENDPOINT:
            self.groups[body["displayName"]] = f"g-{body['displayName']}"
        elif verb == "post" and endpoint == bootstrap_identity.SPS_ENDPOINT:
            self.principals[body["displayName"]] = CREATED_CLIENT_ID
            self.created.append(body["displayName"])
        elif verb == "post" and endpoint == bootstrap_identity.WORKSPACE_SPS_ENDPOINT:
            self.assigned.add(body["displayName"])
            given = {e["value"] for e in body["entitlements"]}
            self.entitlements[body["displayName"]] = given
        elif verb == "patch" and endpoint.startswith(bootstrap_identity.GROUPS_ENDPOINT + "/"):
            group = next(n for n, i in self.groups.items() if endpoint.endswith("/" + i))
            member = body["Operations"][0]["value"][0]["value"].removeprefix("sp-")
            self.members.setdefault(group, set()).add(member)
        elif verb == "patch" and endpoint.startswith(PERMISSIONS):
            catalog = self.grants.setdefault(endpoint.removeprefix(PERMISSIONS), {})
            for change in body["changes"]:
                catalog.setdefault(change["principal"], set()).update(change["add"])
        elif verb == "patch" and endpoint.startswith(
            bootstrap_identity.WORKSPACE_SPS_ENDPOINT + "/"
        ):
            held = self.entitlements.setdefault(endpoint.rsplit("/ws-", 1)[1], set())
            for operation in body["Operations"]:
                held.update(value["value"] for value in operation["value"])
        elif verb == "patch" and endpoint.startswith(
            bootstrap_identity.WAREHOUSE_PERMISSIONS_ENDPOINT + "/"
        ):
            users = self.warehouse_users.setdefault(endpoint.rsplit("/", 1)[1], set())
            users.update(entry["service_principal_name"] for entry in body["access_control_list"])
        else:
            raise AssertionError(f"the fake platform cannot {verb} {endpoint}")


def _bootstrap(monkeypatch: pytest.MonkeyPatch, platform: FakeDatabricks, *argv: str) -> int:
    monkeypatch.setattr(bootstrap_identity, "cli", platform.cli)
    monkeypatch.setattr(bootstrap_identity, "call", platform.call)
    monkeypatch.setattr(bootstrap_identity, "_warehouse", lambda: WAREHOUSE)
    monkeypatch.setattr("sys.argv", ["bootstrap_identity.py", *argv])
    return bootstrap_identity.main()


def _outcome(printed: str) -> dict[str, JsonValue] | None:
    """The command-outcome/v1 envelope in what was printed, or None if there is none."""
    decoder = json.JSONDecoder()
    for start in (index for index, char in enumerate(printed) if char == "{"):
        try:
            parsed, _ = decoder.raw_decode(printed, start)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and parsed.get("contract") == "command-outcome/v1":
            found: dict[str, JsonValue] = parsed
            return found
    return None


def _no_identity_yet(*_: object) -> ProjectIdentity:
    raise AssertionError("bootstrap read the project's identity before the project has one")


def test_a_project_is_bootstrapped_from_names_before_it_has_a_client_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.502: the names a project declares are enough; no identity, no client id is read."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    monkeypatch.setattr(bootstrap_identity, "load", _no_identity_yet)
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    assert platform.created == ["probe-ci"]
    assert platform.assigned == {"probe-ci"}
    assert platform.members["probe_readers"] == {"probe-ci"}, platform.members
    held = platform.grants["probe_catalog"]["probe_readers"]
    assert held == {"USE_CATALOG", "BROWSE"}, platform.grants


def test_the_principals_client_id_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.502: the client id the platform generated is reported, for identity to record."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    assert _bootstrap(monkeypatch, FakeDatabricks(), str(spec)) == 0
    outcome = _outcome(capsys.readouterr().out)
    assert outcome is not None, "no command-outcome/v1 was printed"
    data = outcome.get("data")
    assert isinstance(data, dict), outcome
    assert data.get("ci_client_id") == CREATED_CLIENT_ID, outcome


def test_a_declared_client_id_the_platform_disagrees_with_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.502: a declared ci_client_id that is not the principal's own is refused, not trusted."""
    names = {
        "catalog": "probe_catalog",
        "reader_group": "probe_readers",
        "ci_principal": "probe-ci",
    }
    declared = load(REPO).model_copy(update={**names, "ci_client_id": DECLARED_CLIENT_ID})
    monkeypatch.setattr(bootstrap_identity, "load", lambda *_: declared)
    platform = FakeDatabricks(principals={"probe-ci": CREATED_CLIENT_ID})
    assert _bootstrap(monkeypatch, platform) != 0
    outcome = _outcome(capsys.readouterr().out)
    assert outcome is not None, "no command-outcome/v1 was printed"
    assert outcome.get("outcome") == "refused", outcome
    # REFUSED BEFORE ACCESS: a principal whose client id disagrees is given nothing.
    assert platform.assigned == set(), "a disagreeing principal was assigned to the workspace"
    assert platform.members == {}, platform.members
    assert platform.grants == {}, platform.grants


DEPLOYERS = "probe-ci-deployers"


def test_the_ci_principal_deploys_through_a_deployer_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.522: a deployer group holds schema creation, and the CI principal joins it."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    assert platform.members.get(DEPLOYERS) == {"probe-ci"}, platform.members
    held = platform.grants.get("probe_catalog", {}).get(DEPLOYERS)
    assert held == {"USE_CATALOG", "CREATE_SCHEMA"}, platform.grants


def test_only_the_deployer_group_may_create_schemas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.522: readers stay read-only; CREATE_SCHEMA belongs to the deployer group alone."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    catalog = platform.grants.get("probe_catalog", {})
    creators = {who for who, held in catalog.items() if "CREATE_SCHEMA" in held}
    assert creators == {DEPLOYERS}, catalog
    assert catalog.get("probe_readers") == {"USE_CATALOG", "BROWSE"}, catalog


# F.220: THE GITHUB-DEPLOYED PROD NAMESPACE, provisioned from one spec, every name suffixed.
GH_SPEC = (
    'catalog = "probe_catalog_gh"\nreader_group = "probe_readers_gh"\n'
    'ci_principal = "probe-ci"\nharju_group = "probe_harju_gh"\n'
    'other_group = "probe_other_gh"\noperators_group = "probe_operators_gh"\n'
    'required_suffix = "_gh"\n'
)


def test_the_gh_groups_and_the_operator_membership_are_provisioned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.220: the spec's county and operator groups exist, and the CI principal operates."""
    spec = tmp_path / "names.toml"
    spec.write_text(GH_SPEC, encoding="utf-8")
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    wanted = {"probe_harju_gh", "probe_other_gh", "probe_operators_gh"}
    assert wanted <= set(platform.groups), platform.groups
    assert platform.members.get("probe_operators_gh") == {"probe-ci"}, platform.members
    held = platform.grants.get("probe_catalog_gh", {}).get("probe_readers_gh")
    assert held == {"USE_CATALOG", "BROWSE"}, platform.grants


def test_a_name_without_the_gh_suffix_is_refused_before_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.220: one unsuffixed name, the team's own operators group, and nothing is created."""
    spec = tmp_path / "names.toml"
    spec.write_text(GH_SPEC.replace("probe_operators_gh", "probe_operators"), encoding="utf-8")
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) != 0
    outcome = _outcome(capsys.readouterr().out)
    assert outcome is not None, "no command-outcome/v1 was printed"
    assert outcome.get("outcome") == "refused", outcome
    assert "ERR_BOOTSTRAP_IDENTITY_SUFFIX_MISSING" in json.dumps(outcome), outcome
    assert platform.groups == {}, platform.groups
    assert platform.principals == {}, platform.principals
    assert platform.members == {}, platform.members
    assert platform.grants == {}, platform.grants


# F.235: THE CI PRINCIPAL READS PROD EVIDENCE THROUGH THE SQL WAREHOUSE, AND NOTHING MORE.
def test_an_existing_ci_principal_is_given_sql_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.235: a principal assigned with workspace-access alone is patched to SQL access too."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    platform = FakeDatabricks(principals={"probe-ci": CREATED_CLIENT_ID})
    platform.assigned.add("probe-ci")
    platform.entitlements["probe-ci"] = {"workspace-access"}
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    wanted = {"workspace-access", "databricks-sql-access"}
    assert platform.entitlements["probe-ci"] == wanted, platform.entitlements


def test_the_ci_principal_can_use_the_declared_warehouse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.235: CAN_USE on the declared warehouse, held by the principal's application id."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) == 0
    assert platform.warehouse_users == {WAREHOUSE: {CREATED_CLIENT_ID}}, platform.warehouse_users


def test_an_undeclared_entitlement_is_refused_before_any_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.235: widening the CI principal's entitlements is refused, and nothing is given."""
    spec = tmp_path / "names.toml"
    spec.write_text(SPEC, encoding="utf-8")
    widened = (*bootstrap_identity.CI_ENTITLEMENTS, "allow-cluster-create")
    monkeypatch.setattr(bootstrap_identity, "CI_ENTITLEMENTS", widened)
    platform = FakeDatabricks()
    assert _bootstrap(monkeypatch, platform, str(spec)) != 0
    outcome = _outcome(capsys.readouterr().out)
    assert outcome is not None, "no command-outcome/v1 was printed"
    assert "ERR_BOOTSTRAP_IDENTITY_ENTITLEMENT_UNDECLARED" in json.dumps(outcome), outcome
    assert platform.assigned == set(), "a refused principal was assigned to the workspace"
    assert platform.warehouse_users == {}, platform.warehouse_users
