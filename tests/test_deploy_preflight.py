# tests/test_deploy_preflight.py
"""deploy:preflight judges a deploy before bundle deploy runs (F.181).

Three proofs read the committed bundle and deploy.yml. The rest build a small checkout and
replace the workspace with a script of its answers, so nothing here reaches Databricks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from deploy_preflight import OWNER, main, static

REPO = Path(__file__).resolve().parent.parent
OWNED = "the-declared-owner"
BUNDLE = "\n".join(
    (
        "bundle:",
        "  name: probe",
        "include:",
        "  - resources/*.yml",
        "targets:",
        "  prod:",
        "    mode: production",
        "variables:",
        "  owner_email:",
        "    description: where failures go",
        "  warehouse_id:",
        "    description: the warehouse",
        "",
    )
)
RESOURCES = "\n".join(
    (
        "resources:",
        "  dashboards:",
        "    board:",
        "      display_name: board",
        "  jobs:",
        "    daily:",
        "      name: daily",
        "",
    )
)
WORKFLOW = "\n".join(
    (
        "jobs:",
        "  deploy:",
        "    steps:",
        "      - env:",
        "          BUNDLE_VAR_owner_email: owner",
        "          BUNDLE_VAR_warehouse_id: warehouse",
        "",
    )
)
SET = {OWNER: OWNED, "BUNDLE_VAR_warehouse_id": "w1"}


class Workspace:
    """The workspace as deploy:preflight reads it: a plan, the resolved bundle, lists, a user."""

    def __init__(
        self,
        plan: Mapping[str, object],
        *,
        groups: tuple[str, ...] = ("admins",),
        jobs: tuple[str, ...] = (),
        listed: bool = True,
    ) -> None:
        self.plan = plan
        self.groups = groups
        self.listed = listed
        self.jobs = jobs
        self.asked: list[tuple[str, ...]] = []

    def __call__(self, argv: tuple[str, ...]) -> str:
        self.asked.append(argv)
        if argv[:2] == ("bundle", "plan"):
            return json.dumps(self.plan)
        if argv[:2] == ("bundle", "validate"):
            return json.dumps({"resources": {"jobs": {"daily": {"name": "daily"}}}})
        if argv[:2] == ("users", "list"):
            rows = [{"display": group} for group in self.groups]
            users = [{"userName": "u", "groups": rows}] if self.listed else []
            return json.dumps(users)
        if argv[:2] == ("jobs", "list"):
            return json.dumps([{"settings": {"name": name}} for name in self.jobs])
        return "[]"


def _checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    (root / "resources").mkdir(parents=True)
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / "databricks.yml").write_text(BUNDLE, encoding="utf-8")
    (root / "resources" / "board.yml").write_text(RESOURCES, encoding="utf-8")
    (root / ".github" / "workflows" / "deploy.yml").write_text(WORKFLOW, encoding="utf-8")
    return root


def _run(
    tmp_path: Path,
    workspace: Workspace,
    capsys: pytest.CaptureFixture[str],
    environ: dict[str, str] | None = None,
) -> tuple[int, dict[str, object], str]:
    given = SET if environ is None else environ
    code = main(["prod"], root=_checkout(tmp_path), environ=given, read=workspace)
    out = capsys.readouterr().out
    printed: dict[str, object] = json.loads(out)
    return code, printed, out


def test_every_required_variable_is_supplied_to_the_prod_deploy() -> None:
    """Each variable databricks.yml declares without a default is a BUNDLE_VAR in deploy.yml."""
    request = static(REPO, "prod", {})
    assert request.required, request
    missing = set(request.required) - set(request.supplied)
    assert not missing, missing


def test_an_unset_required_variable_is_refused_by_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unset variable is named, and nothing in the workspace is read before the refusal."""
    workspace = Workspace({"plan": {}})
    code, printed, _ = _run(tmp_path, workspace, capsys, {OWNER: OWNED})
    assert code == 2, printed
    message = str(printed["message"])
    assert "ERR_DEPLOY_PREFLIGHT_VARIABLE_UNSET" in message, message
    assert "BUNDLE_VAR_warehouse_id" in message, message
    assert workspace.asked == [], workspace.asked


def test_the_prod_dashboard_is_a_bundle_resource_not_a_typed_id() -> None:
    """Prod declares a dashboard resource, types no dashboard id, and the job refers to its key."""
    request = static(REPO, "prod", {})
    assert request.dashboards, request
    assert request.typed_dashboard_ids == (), request.typed_dashboard_ids
    daily = (REPO / "resources" / "daily_job.yml").read_text(encoding="utf-8")
    assert "${resources.dashboards." in daily


def test_an_action_on_a_resource_the_bundle_did_not_create_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A plan that updates a key the bundle does not declare is refused; its own key is not."""
    plan = {
        "plan": {
            "resources.jobs.daily": {"action": "update"},
            "resources.jobs.stranger": {"action": "update"},
        }
    }
    code, printed, _ = _run(tmp_path, Workspace(plan), capsys)
    assert code == 2, printed
    assert "ERR_DEPLOY_PREFLIGHT_RESOURCE_FOREIGN" in str(printed["message"]), printed
    data = printed["data"]
    assert isinstance(data, dict), printed
    assert data["foreign"] == ["resources.jobs.stranger"], data


def test_a_workspace_without_the_account_owner_as_admin_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An owner outside the admins group stops the deploy, and the address is never printed."""
    skipped = {"plan": {"resources.jobs.daily": {"action": "skip"}}}
    workspace = Workspace(skipped, groups=("users",))
    code, printed, out = _run(tmp_path, workspace, capsys)
    assert code == 2, printed
    assert "ERR_DEPLOY_PREFLIGHT_OWNER_NOT_ADMIN" in str(printed["message"]), printed
    assert OWNED not in out, out


def test_an_owner_address_no_user_holds_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.203: an address no workspace user holds is named so, not as an owner outside admins."""
    skipped = {"plan": {"resources.jobs.daily": {"action": "skip"}}}
    code, printed, out = _run(tmp_path, Workspace(skipped, listed=False), capsys)
    assert code == 2, printed
    message = str(printed["message"])
    assert "ERR_DEPLOY_PREFLIGHT_OWNER_UNLISTED" in message, message
    assert "ERR_DEPLOY_PREFLIGHT_OWNER_NOT_ADMIN" not in message, message
    assert OWNED not in out, out


def test_an_owner_shown_without_groups_is_named_unread(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.203: a listed owner shown no groups is unproven admin, not refused as outside admins."""
    skipped = {"plan": {"resources.jobs.daily": {"action": "skip"}}}
    code, printed, _ = _run(tmp_path, Workspace(skipped, groups=()), capsys)
    assert code == 2, printed
    message = str(printed["message"])
    assert "ERR_DEPLOY_PREFLIGHT_OWNER_GROUPS_UNREAD" in message, message
    assert "ERR_DEPLOY_PREFLIGHT_OWNER_NOT_ADMIN" not in message, message


def test_a_create_whose_name_a_workspace_object_holds_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A planned create of a job whose name the workspace already lists is refused."""
    created = {"plan": {"resources.jobs.daily": {"action": "create"}}}
    workspace = Workspace(created, jobs=("daily",))
    code, printed, _ = _run(tmp_path, workspace, capsys)
    assert code == 2, printed
    assert "ERR_DEPLOY_PREFLIGHT_NAME_TAKEN" in str(printed["message"]), printed


def test_a_judged_plan_with_the_owner_still_admin_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every input supplied, the plan on the bundle's own keys, the owner admin: it passes."""
    workspace = Workspace({"plan": {"resources.jobs.daily": {"action": "update"}}})
    code, printed, _ = _run(tmp_path, workspace, capsys)
    assert code == 0, printed
    assert printed["code"] == "preflight_passed", printed


def test_the_prod_deploy_runs_the_preflight_before_it_deploys() -> None:
    """deploy.yml judges the prod deploy before bundle:deploy prod runs."""
    text = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert text.index("mise run run deploy:preflight prod") < text.index(
        "mise run run bundle:deploy prod"
    ), text
