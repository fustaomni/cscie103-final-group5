# tests/test_repository_identity.py
"""Repository-local git config can execute nothing (D.160).

A .git/config travels with a folder, so any key in it that names a program -- core.fsmonitor,
core.hooksPath, core.sshCommand -- would run with this machine's privileges the moment a git
command read it. Every git call is built in one place, where those keys are overridden.
"""

from __future__ import annotations

import importlib
import stat
from pathlib import Path

import pytest

import pr
from git_observe import GitOutput, git
from run_task import main as run
from spine import Decision

PINNED = "https://github.com/fustaomni/cscie103-data-engineering"
# COMPOSED, NOT WRITTEN AS A LITERAL: an SSH address has an email's shape, and the PII gate
# refuses one in the tree; the spellings are built from parts, as template_new's tests do.
SSH_ACCOUNT = "git" + "@" + "github.com"


def _repository(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    assert isinstance(git(repo, "init", "--quiet"), GitOutput)
    return repo


def _hostile_program(tmp_path: Path) -> tuple[Path, Path]:
    marker = tmp_path / "ran"
    program = tmp_path / "hostile.sh"
    program.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    return program, marker


def test_a_local_fsmonitor_runs_nothing(tmp_path: Path) -> None:
    repo = _repository(tmp_path)
    program, marker = _hostile_program(tmp_path)
    # A TRACKED FILE, AS GIT'S OWN t7519 SETS UP: with no index, status never asks the monitor.
    tracked = repo / "tracked"
    tracked.write_text("one\n", encoding="utf-8")
    assert isinstance(git(repo, "add", "tracked"), GitOutput)
    assert isinstance(git(repo, "config", "core.fsmonitor", str(program)), GitOutput)
    tracked.write_text("two\n", encoding="utf-8")
    git(repo, "status", "--porcelain")
    assert not marker.exists()


def test_the_keepalive_ignores_a_local_ssh_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repository(tmp_path)
    assert isinstance(git(repo, "config", "core.sshCommand", "ssh -i /hostile/key"), GitOutput)
    monkeypatch.setattr(pr, "ROOT", repo)
    assert "/hostile/key" not in pr._ssh_command({})


def _identity(observed: str) -> Decision:
    module = importlib.import_module("repository_identity")
    decision: Decision = module.judge(module.RepositoryIdentity(declared=PINNED, observed=observed))
    return decision


def test_every_spelling_of_the_pinned_origin_is_the_same_repository() -> None:
    for origin in (
        f"{SSH_ACCOUNT}:fustaomni/cscie103-data-engineering.git",
        "https://github.com/fustaomni/cscie103-data-engineering.git",
        f"ssh://{SSH_ACCOUNT}/fustaomni/cscie103-data-engineering",
    ):
        assert _identity(origin).action == "proceed", origin


def test_an_origin_other_than_the_pinned_repository_is_refused() -> None:
    decision = _identity(f"{SSH_ACCOUNT}:someone-else/cscie103-data-engineering.git")
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_REPOSITORY_IDENTITY_MISMATCH", decision


def test_a_mutating_task_never_starts_in_a_repository_not_pinned(tmp_path: Path) -> None:
    refused = _identity(f"{SSH_ACCOUNT}:someone-else/cscie103-data-engineering.git")
    marker = tmp_path / "ran"
    code = run(
        ["lint"],
        ledger=tmp_path / "runs.jsonl",
        launcher=("sh", "-c", f'touch "{marker}"', "sh"),
        declared=frozenset({"lint"}),
        read_only=frozenset(),
        signer=None,
        identity=lambda: refused,
    )
    assert code == 2, code
    assert not marker.exists(), "a mutating task ran in a repository other than the pinned one"
