# tests/test_worktree_request.py
"""Each worktree request is typed, judged and recorded before anything is created (D.135).

GIT IS FAKED AT worktree.py'S OWN SEAMS, as test_worktree_claim.py fakes them, so no proof
adds a worktree to this repository or pushes to its origin.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree

UNPLANNED = "no-step-plans-this"


class _StoppedError(Exception):
    """Raised where setup would begin, so a proof ends before anything runs."""


def _fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(list(args), 0, "", "")

    def git(*args: str, **_: object) -> str:
        calls.append(args)
        return ""

    def filled(_root: Path, path: Path, branch: str | None, start: str, *_: object) -> None:
        flags = ("--detach",) if branch is None else ("-b", branch)
        calls.append(("worktree", "add", *flags, str(path), start))
        path.mkdir()

    def stopped(*_: object, **__: object) -> object:
        raise _StoppedError

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / f"hub-{slug}")
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", git)
    monkeypatch.setattr(worktree, "add_filled", filled)
    monkeypatch.setattr(worktree, "setup_environment", stopped)
    return calls


@pytest.fixture(autouse=True)
def _develop_supplied(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.281: origin/develop is each clone's own state, so these tests supply its steps."""
    import worktree_request

    monkeypatch.setattr(worktree_request, "develop_steps", lambda branch, root=None: ())


def test_an_uppercase_slug_is_refused_before_anything_is_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.135: a slug is lowercase kebab-case, refused by the policy before git runs."""
    calls = _fake(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="ERR_WORKTREE_REQUEST_SLUG"):
        worktree.cmd_add("Worktree-Authz")
    assert calls == [("fetch", "origin", "--prune", "--quiet")], calls


def test_a_branch_no_planned_step_declares_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.135: a worktree is requested for a planned step's purpose, or not at all."""
    calls = _fake(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="ERR_WORKTREE_REQUEST_UNPLANNED"):
        worktree.cmd_add(UNPLANNED)
    assert calls == [("fetch", "origin", "--prune", "--quiet")], calls


def test_a_step_whose_done_when_is_met_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.601: a branch's planned step whose done_when already holds opens no worktree.

    HERMETIC (D.135): the plan is each project's own data, so it is supplied at the seams
    observe() and done_steps() read it from; its evidence is a file every project has.
    """
    import types

    import worktree_request
    from plan_models import PathEvidence, Step

    done = Step(
        id="D.601",
        title="A step whose evidence already holds",
        thread="D",
        branch="feature/safe-exec",
        done_when=(PathEvidence(kind="path", path="pyproject.toml"),),
    )

    def planned(branch: str, root: object) -> tuple[str, ...]:
        return ("D.601",) if branch == "feature/safe-exec" else ()

    def loaded(root: object) -> tuple[object, object, object]:
        return types.SimpleNamespace(steps=(done,)), None, None

    monkeypatch.setattr(worktree_request, "branch_steps", planned)
    monkeypatch.setattr(worktree_request, "load", loaded)
    calls = _fake(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="ERR_WORKTREE_REQUEST_DONE"):
        worktree.cmd_add("safe-exec")
    assert calls == [("fetch", "origin", "--prune", "--quiet")], calls


def test_an_authorized_request_records_its_principal_and_purpose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D.135: the request names who asked and the planned step it is for, and proceeds."""
    import worktree_request
    from worktree_request import judge, observe

    # HERMETIC (D.135): the plan is each project's own data, so the step is supplied at the
    # seam observe() reads it from; a project generated with another plan proves the same.
    def planned(branch: str, root: object) -> tuple[str, ...]:
        return ("D.135",) if branch == "feature/worktree-authz" else ()

    # The step is open: nothing on its branch is done yet, supplied at the same seam (D.601).
    def nothing_done(branch: str, root: object) -> tuple[str, ...]:
        return ()

    monkeypatch.setattr(worktree_request, "branch_steps", planned)
    monkeypatch.setattr(worktree_request, "done_steps", nothing_done)

    request = observe("worktree-authz", principal="probe-principal")
    assert request.contract == "worktree-request/v1", request
    assert (request.branch, request.principal) == ("feature/worktree-authz", "probe-principal")
    assert "D.135" in request.purpose, request
    assert judge(request).action == "proceed", request


def test_a_refused_request_leaves_no_directory_branch_or_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.135, F.281: a refused request runs only the fetch, so nothing is left to clean up."""
    calls = _fake(tmp_path, monkeypatch)
    with pytest.raises(SystemExit):
        worktree.cmd_add(UNPLANNED)
    assert not (tmp_path / f"hub-{UNPLANNED}").exists()
    assert calls == [("fetch", "origin", "--prune", "--quiet")], calls
