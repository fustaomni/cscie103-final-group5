# scripts/repo_check.py
"""repo:check -- the repository's merge settings against their declared contract (D.345).

THE POLICY IS DATA. contracts/repository-settings.json declares the five merge settings once;
repo:configure applies them, and this reads GitHub's answer back and judges it, read-only.

A MISSING FIELD IS NOT FALSE. GitHub returns merge settings only to a caller with administrative
read and omits them otherwise. An omitted setting is not visible, so the check halts: it is never
read as disabled. Only a setting GitHub shows with another value is refused, by the policy's code.

Ported from cs1090a-data-science and cs1090a-recsys.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, StrictBool, StrictStr

from check_ruleset import Gh, _asked, _gh, _read
from command_outcome import announce
from contract_base import Contract, Reading
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "repo_check"
ENTRYPOINT = "data.runs.repo_check.deny"
SUBJECT = "repo_check"
COMMAND = "repo:check"
SETTINGS = "repos/{owner}/{repo}"
DECLARED = ROOT / "contracts" / "repository-settings.json"
# F.139: the environment deploy.yml's deploy job runs in, and the refs GitHub lets deploy to it.
ENVIRONMENT = "repos/{owner}/{repo}/environments/production"
BRANCH_POLICIES = f"{ENVIRONMENT}/deployment-branch-policies"
# F.169: GitHub answers the Actions workflow permissions apart from the merge settings.
WORKFLOW = f"{SETTINGS}/actions/permissions/workflow"


class MergeSettings(Contract):
    """The merge settings and the default branch the repository must hold, strictly typed."""

    allow_auto_merge: StrictBool
    allow_merge_commit: StrictBool
    allow_squash_merge: StrictBool
    allow_rebase_merge: StrictBool
    delete_branch_on_merge: StrictBool
    # F.117: GitHub shows the default branch's README, which is rendered on develop.
    default_branch: StrictStr


class WorkflowPermissions(Contract):
    """The Actions workflow permissions the repository must hold (F.169).

    The README refresh opens its pull request with GITHUB_TOKEN, which GitHub refuses unless
    Actions may create pull requests; the token itself reads by default.
    """

    default_workflow_permissions: Literal["read", "write"]
    can_approve_pull_request_reviews: StrictBool


class DeclaredSettings(MergeSettings):
    """Every value repo:check compares: the merge settings and the workflow permissions."""

    default_workflow_permissions: Literal["read", "write"]
    can_approve_pull_request_reviews: StrictBool


class SettingsFile(Contract):
    """repository-settings/v3: contracts/repository-settings.json, as committed."""

    CONTRACT_ID: ClassVar[str] = "repository-settings/v3"

    comment: str = Field(default="", alias="$comment")
    contract: Literal["repository-settings/v3"] = "repository-settings/v3"
    settings: MergeSettings
    workflow: WorkflowPermissions


class _Observed(Reading):
    """GitHub's repository answer: a setting it omits is None, never false."""

    allow_auto_merge: StrictBool | None = None
    allow_merge_commit: StrictBool | None = None
    allow_squash_merge: StrictBool | None = None
    allow_rebase_merge: StrictBool | None = None
    delete_branch_on_merge: StrictBool | None = None
    default_branch: StrictStr | None = None


class _ObservedWorkflow(Reading):
    """GitHub's Actions workflow answer: a permission it omits is None, never a default."""

    default_workflow_permissions: StrictStr | None = None
    can_approve_pull_request_reviews: StrictBool | None = None


class _BranchPolicy(Reading):
    """An environment's deployment_branch_policy; GitHub sends null when any branch may deploy."""

    protected_branches: StrictBool
    custom_branch_policies: StrictBool


class _Environment(Reading):
    """GitHub's answer for the production environment."""

    deployment_branch_policy: _BranchPolicy | None = None


class _Rule(Reading):
    """One deployment branch or tag rule."""

    name: StrictStr
    type: StrictStr = "branch"


class _Rules(Reading):
    """The production environment's deployment branch and tag rules."""

    branch_policies: tuple[_Rule, ...] = ()


class ProductionPolicy(Contract):
    """Which refs GitHub lets deploy to production, as it reports them (F.139)."""

    mode: Literal["any", "protected", "custom"]
    refs: tuple[str, ...] = ()


class SettingsState(Contract):
    """repository-settings-state/v3: the declared settings and what GitHub reported."""

    CONTRACT_ID: ClassVar[str] = "repository-settings-state/v3"

    contract: Literal["repository-settings-state/v3"] = "repository-settings-state/v3"
    declared: DeclaredSettings
    observed: dict[str, bool | str | None]
    # F.139: read by repo:check alone; repo:configure applies merge settings and leaves it None.
    production: ProductionPolicy | None = None


def _settings_file(path: Path) -> SettingsFile:
    return SettingsFile.model_validate_json(path.read_text(encoding="utf-8"))


def declared(path: Path = DECLARED) -> MergeSettings:
    """The committed merge policy: one copy, read by repo:configure and repo:check alike."""
    return _settings_file(path).settings


def declared_workflow(path: Path = DECLARED) -> WorkflowPermissions:
    """The committed Actions workflow permissions, from the same file as the merge policy."""
    return _settings_file(path).workflow


def observe_settings(gh: Gh, path: Path = DECLARED) -> SettingsState:
    """GitHub's settings beside the declared ones; a silent or odd answer is raised."""
    seen = _read(_Observed, _asked(gh, SETTINGS), SETTINGS)
    merge = {name: getattr(seen, name) for name in MergeSettings.model_fields}
    actions = _read(_ObservedWorkflow, _asked(gh, WORKFLOW), WORKFLOW)
    flow = {name: getattr(actions, name) for name in WorkflowPermissions.model_fields}
    observed = {**merge, **flow}
    both = {**declared(path).model_dump(), **declared_workflow(path).model_dump()}
    return SettingsState(declared=DeclaredSettings.model_validate(both), observed=observed)


def not_visible(state: SettingsState) -> tuple[str, ...]:
    """The declared settings GitHub did not show: not visible, which is not disabled."""
    return tuple(name for name, value in state.observed.items() if value is None)


def hidden_reason(hidden: tuple[str, ...]) -> str:
    """Why a hidden setting cannot be verified, naming each one."""
    names = ", ".join(hidden)
    return f"GitHub did not return {names}; administrative read is needed to verify them"


def observe_production(gh: Gh) -> ProductionPolicy:
    """The refs GitHub lets deploy to production; a missing environment is raised, not passed."""
    found = _read(_Environment, _asked(gh, ENVIRONMENT), ENVIRONMENT).deployment_branch_policy
    if found is None:
        return ProductionPolicy(mode="any")
    if found.protected_branches:
        return ProductionPolicy(mode="protected")
    rules = _read(_Rules, _asked(gh, BRANCH_POLICIES), BRANCH_POLICIES).branch_policies
    refs = tuple(sorted(f"{rule.type}:{rule.name}" for rule in rules))
    return ProductionPolicy(mode="custom", refs=refs)


def observe_state(gh: Gh) -> SettingsState:
    """The merge settings and the production environment, as one state repo:check judges."""
    return observe_settings(gh).model_copy(update={"production": observe_production(gh)})


def main(*, gh: Gh = _gh) -> int:
    """Read the settings back, judge them, and exit from the decision alone."""
    try:
        state = observe_state(gh)
    except (ToolFailedError, ToolOutputUnreadableError) as unreadable:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, unreadable.message)
        detail = {"decision": stopped.model_dump(mode="json"), "error": unreadable.as_dict()}
        reason = unreadable.message
        return enforce(announce(COMMAND, stopped, "settings_unreadable", reason, detail))
    hidden = not_visible(state)
    if hidden:
        reason = hidden_reason(hidden)
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        data = {**state.model_dump(mode="json"), "decision": stopped.model_dump(mode="json")}
        return enforce(announce(COMMAND, stopped, "settings_not_visible", reason, data))
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**state.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        code = refusal_code(decision, "settings_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = (
        "merge commits only, auto-merge allowed, merged branches deleted, "
        "Actions reads by default and may open pull requests, "
        "and production deploys from main alone"
    )
    return enforce(announce(COMMAND, decision, "settings_verified", message, data))


if __name__ == "__main__":
    raise SystemExit(main())
