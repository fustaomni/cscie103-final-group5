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


class MergeSettings(Contract):
    """The merge settings and the default branch the repository must hold, strictly typed."""

    allow_auto_merge: StrictBool
    allow_merge_commit: StrictBool
    allow_squash_merge: StrictBool
    allow_rebase_merge: StrictBool
    delete_branch_on_merge: StrictBool
    # F.117: GitHub shows the default branch's README, which is rendered on develop.
    default_branch: StrictStr


class SettingsFile(Contract):
    """repository-settings/v1: contracts/repository-settings.json, as committed."""

    CONTRACT_ID: ClassVar[str] = "repository-settings/v1"

    comment: str = Field(default="", alias="$comment")
    contract: Literal["repository-settings/v1"] = "repository-settings/v1"
    settings: MergeSettings


class _Observed(Reading):
    """GitHub's repository answer: a setting it omits is None, never false."""

    allow_auto_merge: StrictBool | None = None
    allow_merge_commit: StrictBool | None = None
    allow_squash_merge: StrictBool | None = None
    allow_rebase_merge: StrictBool | None = None
    delete_branch_on_merge: StrictBool | None = None
    default_branch: StrictStr | None = None


class SettingsState(Contract):
    """repository-settings-state/v1: the declared settings and what GitHub reported."""

    CONTRACT_ID: ClassVar[str] = "repository-settings-state/v1"

    contract: Literal["repository-settings-state/v1"] = "repository-settings-state/v1"
    declared: MergeSettings
    observed: dict[str, bool | str | None]


def declared(path: Path = DECLARED) -> MergeSettings:
    """The committed merge policy: one copy, read by repo:configure and repo:check alike."""
    return SettingsFile.model_validate_json(path.read_text(encoding="utf-8")).settings


def observe_settings(gh: Gh, path: Path = DECLARED) -> SettingsState:
    """GitHub's settings beside the declared ones; a silent or odd answer is raised."""
    seen = _read(_Observed, _asked(gh, SETTINGS), SETTINGS)
    observed = {name: getattr(seen, name) for name in MergeSettings.model_fields}
    return SettingsState(declared=declared(path), observed=observed)


def not_visible(state: SettingsState) -> tuple[str, ...]:
    """The declared settings GitHub did not show: not visible, which is not disabled."""
    return tuple(name for name, value in state.observed.items() if value is None)


def hidden_reason(hidden: tuple[str, ...]) -> str:
    """Why a hidden setting cannot be verified, naming each one."""
    names = ", ".join(hidden)
    return f"GitHub did not return {names}; administrative read is needed to verify them"


def main(*, gh: Gh = _gh) -> int:
    """Read the settings back, judge them, and exit from the decision alone."""
    try:
        state = observe_settings(gh)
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
    message = "merge commits only, auto-merge allowed, and merged branches deleted"
    return enforce(announce(COMMAND, decision, "settings_verified", message, data))


if __name__ == "__main__":
    raise SystemExit(main())
