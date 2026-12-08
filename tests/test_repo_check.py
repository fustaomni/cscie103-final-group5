# tests/test_repo_check.py
"""repo:check verifies the repository's merge settings against their declared contract (D.345).

Ported from cs1090a-data-science and cs1090a-recsys. GitHub returns merge settings only to a
caller with administrative read and omits them otherwise, so an omitted setting is not visible,
never a disabled one: it halts. Only a setting GitHub shows with another value is refused.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
DECLARED: dict[str, bool | str] = {
    "allow_auto_merge": True,
    "allow_merge_commit": True,
    "allow_squash_merge": False,
    "allow_rebase_merge": False,
    "delete_branch_on_merge": True,
    "default_branch": "main",
}


MAIN_ONLY: dict[str, object] = {
    "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
}
RULES_MAIN: dict[str, object] = {
    "total_count": 1,
    "branch_policies": [{"name": "main", "type": "branch"}],
}
WORKFLOW = "repos/{owner}/{repo}/actions/permissions/workflow"
WORKFLOW_DECLARED: dict[str, bool | str] = {
    "default_workflow_permissions": "read",
    "can_approve_pull_request_reviews": True,
}
WORKFLOW_DIFFERENCES: tuple[tuple[str, bool | str], ...] = (
    ("default_workflow_permissions", "write"),
    ("can_approve_pull_request_reviews", False),
)


def _github(
    answer: dict[str, bool | str] | None,
    environment: dict[str, object] = MAIN_ONLY,
    rules: dict[str, object] = RULES_MAIN,
    workflow: dict[str, bool | str] = WORKFLOW_DECLARED,
) -> Callable[[Sequence[str]], str | None]:
    """GitHub answering the settings and production reads; anything else, or silence, is None."""
    from repo_check import BRANCH_POLICIES, ENVIRONMENT, SETTINGS

    def gh(args: Sequence[str]) -> str | None:
        if answer is None:
            return None
        replies: dict[str, object] = {
            SETTINGS: {"full_name": "fustaomni/cscie103-data-engineering", **answer},
            ENVIRONMENT: environment,
            BRANCH_POLICIES: rules,
            WORKFLOW: workflow,
        }
        if len(args) != 2 or args[0] != "api" or args[1] not in replies:
            return None
        return json.dumps(replies[args[1]])

    return gh


def test_declared_settings_github_shows_are_verified(capsys: pytest.CaptureFixture[str]) -> None:
    from repo_check import main

    code = main(gh=_github(DECLARED))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    assert outcome["code"] == "settings_verified", outcome


def test_a_differing_setting_is_refused_by_its_code(capsys: pytest.CaptureFixture[str]) -> None:
    from repo_check import main

    code = main(gh=_github({**DECLARED, "allow_squash_merge": True}))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "settings_refused", outcome
    assert "[ERR_REPO_CHECK_SETTING_DIFFERS]" in outcome["message"], outcome
    assert "allow_squash_merge" in outcome["message"], outcome


def test_an_omitted_setting_halts_as_not_visible(capsys: pytest.CaptureFixture[str]) -> None:
    from repo_check import main

    omitted = {name: value for name, value in DECLARED.items() if name != "allow_auto_merge"}
    code = main(gh=_github(omitted))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "settings_not_visible", outcome
    assert "allow_auto_merge" in outcome["message"], outcome


def test_a_silent_gh_halts_as_unreadable(capsys: pytest.CaptureFixture[str]) -> None:
    from repo_check import main

    code = main(gh=_github(None))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "settings_unreadable", outcome


def test_the_merge_policy_is_declared_once() -> None:
    """The five values live in one file, which both repo:configure and repo:check read."""
    copies = sorted(
        path.name
        for path in (ROOT / "scripts").glob("*.py")
        if "allow_squash_merge=" in path.read_text(encoding="utf-8")
    )
    assert copies == [], copies
    text = (ROOT / "contracts" / "repository-settings.json").read_text(encoding="utf-8")
    declared = json.loads(text)
    assert declared["contract"] == "repository-settings/v3", declared
    assert declared["settings"] == DECLARED, declared


def test_the_default_branch_is_declared_and_verified(capsys: pytest.CaptureFixture[str]) -> None:
    """F.117: main is declared the default branch; GitHub showing another is refused."""
    from repo_check import declared, main

    assert declared().default_branch == "main"
    code = main(gh=_github({**DECLARED, "default_branch": "develop"}))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_REPO_CHECK_SETTING_DIFFERS]" in outcome["message"], outcome
    assert "default_branch" in outcome["message"], outcome


def test_the_production_environment_is_main_only_and_verified(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.139: GitHub lets main alone deploy to production, and repo:check reads that back."""
    from repo_check import main

    code = main(gh=_github(DECLARED))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    production = outcome["data"]["production"]
    assert production == {"mode": "custom", "refs": ["branch:main"]}, outcome


OPEN_TO_MORE: tuple[tuple[dict[str, object], dict[str, object]], ...] = (
    ({"deployment_branch_policy": None}, RULES_MAIN),
    (
        {
            "deployment_branch_policy": {
                "protected_branches": True,
                "custom_branch_policies": False,
            },
        },
        RULES_MAIN,
    ),
    (
        MAIN_ONLY,
        {
            "total_count": 2,
            "branch_policies": [
                {"name": "develop", "type": "branch"},
                {"name": "main", "type": "branch"},
            ],
        },
    ),
    (MAIN_ONLY, {"total_count": 1, "branch_policies": [{"name": "*", "type": "branch"}]}),
)


def test_a_production_environment_open_to_another_branch_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.139: any branch, protected branches, or any rule but main alone is refused by its code."""
    from repo_check import main

    for environment, rules in nonempty(OPEN_TO_MORE):
        code = main(gh=_github(DECLARED, environment, rules))
        outcome = json.loads(capsys.readouterr().out)
        assert code != 0, outcome
        assert "[ERR_REPO_CHECK_PRODUCTION_REFS]" in outcome["message"], outcome


def test_the_actions_workflow_permissions_are_declared_and_verified(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.169: Actions reads by default and may open the README refresh's pull request."""
    from repo_check import main

    text = (ROOT / "contracts" / "repository-settings.json").read_text(encoding="utf-8")
    assert json.loads(text).get("workflow") == WORKFLOW_DECLARED, text
    code = main(gh=_github(DECLARED))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    observed = outcome["data"]["observed"]
    for name, value in nonempty(WORKFLOW_DECLARED.items()):
        assert observed.get(name) == value, outcome


def test_an_actions_permission_that_differs_is_refused_by_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.169: GitHub showing another workflow permission is refused, naming the setting."""
    from repo_check import main

    for name, value in nonempty(WORKFLOW_DIFFERENCES):
        code = main(gh=_github(DECLARED, workflow={**WORKFLOW_DECLARED, name: value}))
        outcome = json.loads(capsys.readouterr().out)
        assert code != 0, outcome
        assert "[ERR_REPO_CHECK_SETTING_DIFFERS]" in outcome["message"], outcome
        assert name in outcome["message"], outcome
