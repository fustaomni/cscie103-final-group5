# tests/test_branches_prune_reason.py
"""F.251: branches:prune names why git refused a deletion, never only that it refused."""

from __future__ import annotations

import subprocess

import pytest

import branches_prune
from branches_prune import Candidate, delete_branch


def _refusing(stderr: str) -> object:
    """A git that refuses every call with the given words on stderr."""

    def run(*args: str, cwd: object = None) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(args), 1, "", stderr)

    return run


def test_a_refused_remote_delete_names_gits_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A push --delete the remote refuses comes back as the remote's own words."""
    monkeypatch.setattr(branches_prune, "git", _refusing("remote: error: refused by rule\n"))
    candidate = Candidate(where="remote", name="feature/shipped", merged=True, held_by=None)
    assert delete_branch(candidate) == "remote: error: refused by rule"


def test_a_refused_local_delete_names_gits_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A branch -d git refuses comes back as git's own words, and silence is still named."""
    monkeypatch.setattr(branches_prune, "git", _refusing("error: branch not fully merged\n"))
    candidate = Candidate(where="local", name="feature/done", merged=True, held_by=None)
    assert delete_branch(candidate) == "error: branch not fully merged"
    monkeypatch.setattr(branches_prune, "git", _refusing(""))
    assert delete_branch(candidate) == "git exited 1 with no message"
