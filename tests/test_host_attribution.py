# tests/test_host_attribution.py
"""D.686: what the hosting service shows is judged like a commit message.

host:attribution reads, through the host's API, a repository's contributors, the commit
messages its pull-request refs keep, and its pull request, issue, comment and release texts.
runs.host_attribution refuses a contributor no contract declares, a trailer that
contracts/trailers.toml does not declare (in a kept commit or in a text), so the host can
show no attribution the repository did not declare.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

REPO = "owner/project"
Payload = list[dict[str, object]]
TRAILERS = 'contract = "trailers/v2"\nkeys = ["Plan-Step"]\n'
COLLABORATORS = 'contract = "collaborators/v1"\ncollaborators = []\n'
MAINTAINERS = 'contract = "maintainers/v1"\nmaintainers = ["owner-person"]\n'
AUTOMATIONS = 'contract = "automations/v1"\nautomations = ["github-actions[bot]"]\n'
PULLS = f"repos/{REPO}/pulls?state=all"
KEPT = f"repos/{REPO}/pulls/1/commits"


def _clean() -> dict[str, Payload]:
    """A host showing only declared attribution."""
    return {
        f"repos/{REPO}/contributors": [{"login": "owner-person"}],
        PULLS: [{"number": 1, "title": "feat: one", "body": "Adds one.\n\nPlan-Step: D.1"}],
        KEPT: [{"commit": {"message": "feat: one\n\nPlan-Step: D.1"}}],
        f"repos/{REPO}/issues?state=all": [],
        f"repos/{REPO}/issues/comments": [],
        f"repos/{REPO}/pulls/comments": [],
        f"repos/{REPO}/releases": [],
    }


def _gate() -> ModuleType:
    """The observation module, asserted present so a missing gate fails on behaviour."""
    found = importlib.util.find_spec("host_attribution")
    assert found is not None, "scripts/host_attribution.py observes what the host shows"
    return importlib.import_module("host_attribution")


def _root(tmp_path: Path) -> Path:
    """A repository declaring one trailer key, no collaborators and one maintainer."""
    root = tmp_path / "repo"
    (root / "contracts").mkdir(parents=True)
    (root / "contracts" / "trailers.toml").write_text(TRAILERS, encoding="utf-8")
    (root / "contracts" / "collaborators.toml").write_text(COLLABORATORS, encoding="utf-8")
    (root / "contracts" / "maintainers.toml").write_text(MAINTAINERS, encoding="utf-8")
    (root / "contracts" / "automations.toml").write_text(AUTOMATIONS, encoding="utf-8")
    return root


def _judged(
    tmp_path: Path, host: dict[str, Payload], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    def fetch(endpoint: str) -> Payload:
        return host[endpoint]

    code = _gate().main(["--repo", REPO], root=_root(tmp_path), fetch=fetch)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_host_showing_only_declared_attribution_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Declared contributors, declared trailers and no other attribution pass."""
    code, said = _judged(tmp_path, _clean(), capsys)
    assert code == 0, said


def test_a_contributor_the_collaborators_do_not_declare_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A contributor the host lists but no contract declares is refused by name."""
    host = _clean()
    host[f"repos/{REPO}/contributors"].append({"login": "unknown-helper"})
    code, said = _judged(tmp_path, host, capsys)
    assert code == 2, said
    assert "contributor unknown-helper is not declared" in said


def test_an_undeclared_trailer_kept_by_a_pull_request_ref_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A commit a pull-request ref keeps is judged like any commit message."""
    host = _clean()
    kept = "feat: one\n\nHelped-By: Helper <helper@example.invalid>"
    host[KEPT] = [{"commit": {"message": kept}}]
    code, said = _judged(tmp_path, host, capsys)
    assert code == 2, said
    assert "pull request 1 keeps a commit carrying the undeclared trailer Helped-By" in said


def test_a_session_link_in_a_pull_request_text_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A trailer-shaped line in a pull request's text is held to the declared keys."""
    host = _clean()
    body = "Adds one.\n\nPlan-Step: D.1\nSession: https://example.invalid/s/1"
    host[PULLS] = [{"number": 1, "title": "feat: one", "body": body}]
    code, said = _judged(tmp_path, host, capsys)
    assert code == 2, said
    assert "pull request 1 text carries the undeclared trailer Session" in said


def test_a_declared_automation_listed_as_a_contributor_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.213: a GitHub App bot that contracts/automations.toml declares may be listed."""
    host = _clean()
    host[f"repos/{REPO}/contributors"].append({"login": "github-actions[bot]"})
    code, said = _judged(tmp_path, host, capsys)
    assert code == 0, said


def test_a_person_declared_as_an_automation_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.213: automations.toml holds bot logins only, so no person is declared through it."""
    root = _root(tmp_path)
    person = 'contract = "automations/v1"\nautomations = ["unknown-helper"]\n'
    (root / "contracts" / "automations.toml").write_text(person, encoding="utf-8")
    host = _clean()
    host[f"repos/{REPO}/contributors"].append({"login": "unknown-helper"})

    def fetch(endpoint: str) -> Payload:
        return host[endpoint]

    code = _gate().main(["--repo", REPO], root=root, fetch=fetch)
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code != 0, said
    assert "could not be read" in said, said
