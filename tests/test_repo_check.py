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

ROOT = Path(__file__).resolve().parent.parent
DECLARED: dict[str, bool | str] = {
    "allow_auto_merge": True,
    "allow_merge_commit": True,
    "allow_squash_merge": False,
    "allow_rebase_merge": False,
    "delete_branch_on_merge": True,
    "default_branch": "develop",
}


def _github(answer: dict[str, bool | str] | None) -> Callable[[Sequence[str]], str | None]:
    """GitHub answering only the settings read; anything else, or a silent gh, is None."""
    from repo_check import SETTINGS

    def gh(args: Sequence[str]) -> str | None:
        if answer is None or list(args) != ["api", SETTINGS]:
            return None
        return json.dumps({"full_name": "fustaomni/cscie103-data-engineering", **answer})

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
    assert declared["contract"] == "repository-settings/v1", declared
    assert declared["settings"] == DECLARED, declared


def test_the_default_branch_is_declared_and_verified(capsys: pytest.CaptureFixture[str]) -> None:
    """F.117: develop is declared the default branch; GitHub showing another is refused."""
    from repo_check import declared, main

    assert declared().default_branch == "develop"
    code = main(gh=_github({**DECLARED, "default_branch": "main"}))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert "[ERR_REPO_CHECK_SETTING_DIFFERS]" in outcome["message"], outcome
    assert "default_branch" in outcome["message"], outcome
