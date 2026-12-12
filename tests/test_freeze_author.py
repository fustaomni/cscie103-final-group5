# tests/test_freeze_author.py
"""The code freeze is enforced before merge, not only in GitHub settings (F.182).

THE GATE ITSELF IS DRIVEN: each proof builds a fixture repository and a GitHub event payload,
calls the gate's entry point and reads its exit code and the reason runs.freeze_author gave.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import freeze_author
from freeze_author import COLLABORATORS, FREEZE, RELEASER

RELEASER_LOGIN = "release-owner"
QUEUE = "gh-readonly-queue/develop/pr-7-" + "c" * 40
FROZEN = (
    'contract = "freeze/v1"\nholds = true\nreleaser_role = "data-engineer-platform"\n'
    'bots = ["app/github-actions"]\n'
)
HELD = (
    'contract = "collaborators/v1"\n'
    'collaborators = [{ github = "teammate", permission = "pull" }]\n'
)


def _repo(root: Path, collaborators: str = HELD) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / FREEZE).write_text(FROZEN, encoding="utf-8")
    (root / COLLABORATORS).write_text(collaborators, encoding="utf-8")
    return root


def _event(
    root: Path, name: str, payload: dict[str, object], releaser: str = RELEASER_LOGIN
) -> dict[str, str]:
    path = root / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return {"GITHUB_EVENT_NAME": name, "GITHUB_EVENT_PATH": str(path), RELEASER: releaser}


def _pull(login: str) -> dict[str, object]:
    return {"pull_request": {"user": {"login": login}}}


def _nobody(number: int) -> str:
    raise AssertionError(f"#{number} was looked up for an event that names no queued pull request")


def _gated(
    root: Path,
    env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    lookup: freeze_author.Lookup = _nobody,
) -> tuple[int, str]:
    code = freeze_author.main(root=root, env=env, lookup=lookup)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_pull_request_from_the_releaser_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.182: the releaser's own pull request merges while the freeze holds."""
    root = _repo(tmp_path)
    code, said = _gated(root, _event(root, "pull_request", _pull(RELEASER_LOGIN)), capsys)
    assert code == 0, said


def test_a_pull_request_from_anyone_else_is_refused_while_the_freeze_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.182: a teammate's pull request is refused, naming its author."""
    root = _repo(tmp_path)
    code, said = _gated(root, _event(root, "pull_request", _pull("teammate")), capsys)
    assert code != 0, said
    assert "teammate" in said, said


def test_a_merge_group_entry_is_judged_by_its_pull_request_author(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.182: a queue entry carries no author, so the pull request its ref names is read."""
    root = _repo(tmp_path)
    asked: list[int] = []

    def lookup(number: int) -> str:
        asked.append(number)
        return "teammate"

    env = _event(root, "merge_group", {"merge_group": {"head_ref": QUEUE}})
    code, said = _gated(root, env, capsys, lookup)
    assert asked == [7], asked
    assert code != 0, said
    assert "teammate" in said, said


def test_an_unset_releaser_variable_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.182: with RELEASER_LOGIN unset no author is admitted, not even a plausible one."""
    root = _repo(tmp_path)
    env = _event(root, "pull_request", _pull(RELEASER_LOGIN), releaser="")
    code, said = _gated(root, env, capsys)
    assert code != 0, said
    assert RELEASER in said, said


def test_the_declared_collaborators_hold_pull_while_the_freeze_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.182: the committed declaration holds every teammate at pull; a push is refused."""
    committed = freeze_author.observe(env={}).collaborators
    assert committed, committed
    assert {collaborator.permission for collaborator in committed} == {"pull"}, committed
    pushing = _repo(tmp_path, HELD.replace('"pull"', '"push"'))
    code, said = _gated(pushing, _event(pushing, "pull_request", _pull(RELEASER_LOGIN)), capsys)
    assert code != 0, said
    assert "teammate" in said, said
