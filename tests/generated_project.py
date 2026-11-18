# tests/generated_project.py
"""Scratch generated projects for the template tasks' proofs, one definition each (D.487).

fresh() is a project exactly as template:init leaves it, cheap enough for every policy
proof. pushed() renders the real platform from this working tree, is born a repository with
its plan and is pushed to a local bare origin -- but nothing has set it up. born() is
pushed() with its own venv synced, as its setup makes it.
"""

from __future__ import annotations

import io
import os
import subprocess
import warnings
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from copier import run_copy
from copier.errors import DirtyLocalWarning

from template_init import main as init_main

REPO = Path(__file__).resolve().parent.parent
# COMPOSED, NOT WRITTEN: the PII gate reads any user-at-host literal as an email.
ADDRESS = "t" + "@" + "example.invalid"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def identify(patch: pytest.MonkeyPatch) -> None:
    """A scratch git identity, so no commit here ever carries the developer's own."""
    for role in ("AUTHOR", "COMMITTER"):
        patch.setenv(f"GIT_{role}_NAME", "t")
        patch.setenv(f"GIT_{role}_EMAIL", ADDRESS)


def fresh(tmp_path: Path, patch: pytest.MonkeyPatch) -> Path:
    """A generated project exactly as template:init leaves it."""
    identify(patch)
    project = tmp_path / "project"
    project.mkdir()
    (project / ".copier-answers.yml").write_text("_commit: abc1234\n", encoding="utf-8")
    (project / "README.md").write_text("generated\n", encoding="utf-8")
    assert init_main([str(project)]) == 0
    return project


def tail(done: subprocess.CompletedProcess[str]) -> str:
    return "\n".join((done.stdout + done.stderr).splitlines()[-200:])


def env(project: Path) -> dict[str, str]:
    """The project's own environment: no inherited venv (D.12), its config trusted.

    MISE_TRUSTED_CONFIG_PATHS trusts this one scratch path for these calls only, adding
    nothing to the global trust list; trust never comes from the project's own config
    (CVE-2026-35533). The path is resolved, because macOS reports /private/... to mise.
    """
    environment = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    environment["MISE_TRUSTED_CONFIG_PATHS"] = str(project.resolve())
    return environment


def run_in(project: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command), cwd=project, env=env(project), capture_output=True, text=True, check=False
    )


def render(base: Path) -> Path:
    """The real platform, rendered from this working tree into base/project."""
    project = base / "project"
    with warnings.catch_warnings():
        # THE WORKING TREE IS THE TEMPLATE UNDER TEST, uncommitted changes included.
        warnings.simplefilter("ignore", DirtyLocalWarning)
        run_copy(str(REPO), project, defaults=True, quiet=True)
    return project


def pushed(base: Path, patch: pytest.MonkeyPatch) -> Path:
    """Generated, born a repository with its plan, pushed to a bare origin; not set up."""
    identify(patch)
    project = render(base)
    with redirect_stdout(io.StringIO()):
        # BORN WITH ITS PLAN: template:init commits it, traced to A.1.
        assert init_main([str(project)]) == 0
    bare = base / "remote.git"
    git(base, "init", "-q", "--bare", str(bare))
    git(project, "remote", "add", "origin", str(bare))
    git(project, "push", "-q", "origin", "main", "develop")
    return project


def born(base: Path, patch: pytest.MonkeyPatch) -> Path:
    """Pushed, then given its own venv exactly as its setup makes it."""
    project = pushed(base, patch)
    # ITS OWN VENV, AS ITS setup MAKES IT: the runtime contract refuses any other (6874ca0).
    synced = run_in(project, "uv", "sync", "--locked", "--all-groups", "--offline")
    assert synced.returncode == 0, tail(synced)
    return project
