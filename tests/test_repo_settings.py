# tests/test_repo_settings.py
"""repo:configure sets origin to the declared repository (D.90).

D.248 moved the declared repository to fustaomni and recorded that origin still named
ltphongssvn, with no governed task to change a remote. GitHub redirects the old address, but a
redirect is ambient state this repository does not depend on: the remote is a repository
setting, composed from the declaration by the same ssh_url template:publish uses, set, and read
back. The record names the URL before and after, so the change is reported, not only made.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from test_check_ruleset import _answers, _gh, _ruleset
from test_lockfile_drift import bodies

from check_ruleset import LISTING
from gitenv import scrubbed_env
from repo_check import SETTINGS
from repo_configure import RULESET, align_origin, main
from template_publish import ssh_url

DECLARED = "https://github.com/fustaomni/cscie103-data-engineering"
# COMPOSED, NOT WRITTEN: an SSH address has an e-mail's shape, as test_template_new's does.
GITHUB_SSH = "git" + "@" + "github.com:"
STALE = f"{GITHUB_SSH}ltphongssvn/cscie103-data-engineering.git"
# WHAT AN ADMINISTRATIVE READ-BACK SHOWS (D.345): the declared merge settings, all visible.
SHOWN = json.dumps(
    {
        "allow_auto_merge": True,
        "allow_merge_commit": True,
        "allow_squash_merge": False,
        "allow_rebase_merge": False,
        "delete_branch_on_merge": True,
        "default_branch": "main",
    }
)


WORKFLOW = "repos/{owner}/{repo}/actions/permissions/workflow"
WORKFLOW_SHOWN = json.dumps(
    {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": True}
)


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ("git", *args), cwd=root, env=scrubbed_env(), capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def test_origin_is_set_to_the_declared_repository(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "remote", "add", "origin", STALE)
    aligned = align_origin(tmp_path, DECLARED)
    expected = ssh_url("fustaomni/cscie103-data-engineering")
    assert _git(tmp_path, "remote", "get-url", "origin") == expected
    assert (aligned.before, aligned.after) == (STALE, expected), aligned


def _stale(root: Path) -> None:
    _git(root, "init", "-q")
    _git(root, "remote", "add", "origin", STALE)


def test_settings_and_ruleset_are_applied_then_verified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The settings are patched, both declared rulesets put, and the read-back verified (D.302)."""
    _stale(tmp_path)
    calls: list[tuple[str, ...]] = []
    answer = _gh(_answers({SETTINGS: SHOWN, WORKFLOW: WORKFLOW_SHOWN}))

    def gh(args: Sequence[str]) -> str | None:
        calls.append(tuple(args))
        return answer(args)

    assert main(root=tmp_path, declared=DECLARED, gh=gh) == 0
    writes = [call for call in calls if "-X" in call]
    methods = [call[call.index("-X") + 1] for call in writes]
    assert methods == ["PATCH", "PUT", "PUT", "PUT"], writes
    assert writes[2][-1].endswith("ruleset-every-branch.json"), writes
    assert str(RULESET) in writes[1], writes
    outcome = json.loads(capsys.readouterr().out)
    expected = ssh_url("fustaomni/cscie103-data-engineering")
    assert outcome["data"]["origin"]["after"] == expected, outcome


def test_a_ruleset_read_back_wrong_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Applied is not verified: a read-back runs.check_ruleset refuses fails the task."""
    _stale(tmp_path)
    shown = {SETTINGS: SHOWN, WORKFLOW: WORKFLOW_SHOWN}
    gh = _gh(_answers({**shown, f"{LISTING}/7": _ruleset(strict=False, queue=None)}))
    assert main(root=tmp_path, declared=DECLARED, gh=gh) == 2
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["code"] == "settings_refused", outcome
    assert outcome["data"]["decision"]["reason_code"] == "ERR_RULESET_NOT_STRICT", outcome


def test_configure_never_reports_settings_it_did_not_read_back(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.345: GitHub showing no settings back is not verified, however the writes went."""
    _stale(tmp_path)
    gh = _gh(_answers({SETTINGS: "{}", WORKFLOW: WORKFLOW_SHOWN}))
    assert main(root=tmp_path, declared=DECLARED, gh=gh) != 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["code"] == "settings_not_visible", outcome


def test_the_repo_configure_task_runs_the_governed_module() -> None:
    """The shell body is gone: the task is the module, on the spine (D.89, D.90).

    Equal, not containing: a body that ran the module and kept a raw gh api line would still
    change repository settings off the spine.
    """
    body = bodies()["repo:configure"]
    assert body == "uv run --no-sync python scripts/repo_configure.py", body


def test_the_declared_ruleset_queues_by_merge_commit() -> None:
    """The contract repo:configure applies declares the queue, merging by merge commit (D.331)."""
    declared = json.loads(RULESET.read_text(encoding="utf-8"))
    queues = [rule for rule in declared["rules"] if rule["type"] == "merge_queue"]
    assert len(queues) == 1, declared["rules"]
    parameters = queues[0]["parameters"]
    assert parameters["merge_method"] == "MERGE", parameters
    assert parameters["grouping_strategy"] == "ALLGREEN", parameters


def test_the_workflow_permissions_are_put_as_declared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.169: repo:configure PUTs the declared workflow permissions, then reads them back."""
    _stale(tmp_path)
    calls: list[tuple[str, ...]] = []
    answer = _gh(_answers({SETTINGS: SHOWN, WORKFLOW: WORKFLOW_SHOWN}))

    def gh(args: Sequence[str]) -> str | None:
        calls.append(tuple(args))
        return answer(args)

    assert main(root=tmp_path, declared=DECLARED, gh=gh) == 0
    capsys.readouterr()
    puts = [call for call in calls if WORKFLOW in call and "PUT" in call]
    assert len(puts) == 1, calls
    assert "default_workflow_permissions=read" in puts[0], puts
    approve = puts[0].index("can_approve_pull_request_reviews=true")
    assert puts[0][approve - 1] == "-F", puts
