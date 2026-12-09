# scripts/template_setup.py
"""A generated project's first setup runs inside a run the source records (D.487).

mlops-model-lifecycle's own run wrapper could not record its first setup: the recorder
imports pydantic, and a fresh .venv has none until setup fills it. So the source runs that
setup, as worktree:add runs a new worktree's (D.12): the caller's VIRTUAL_ENV removed, the
project's own mise run setup, streamed, inside this recorded run. Trust is never granted
here: an untrusted mise.toml fails inside setup in mise's own words (CVE-2026-35533).
Python observes; policies/runs/template/setup decides.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from setup_env import setup_environment
from spine import decide, enforce, evaluate, halted, reasons, refusal_code
from template_init import ROOT
from template_init import observe as observe_birth
from template_publish import _hooks_installed

ENTRYPOINT = "data.runs.template.setup.deny"
COMMAND = "template:setup"
SUBJECT = "template_setup"
POLICY = Path(__file__).resolve().parent.parent / "policies" / "runs" / "template" / "setup"
USAGE = "usage: mise run run template:setup <destination>"
Setup = Callable[[Path], int]


class SetupRequest(Contract):
    """template-setup/v1: a generated project about to take its first setup, as observed."""

    CONTRACT_ID: ClassVar[str] = "template-setup/v1"

    contract: Literal["template-setup/v1"] = "template-setup/v1"
    destination: str
    answers_present: bool
    is_repository: bool
    inside_source: bool
    has_origin: bool
    hooks_installed: bool


def _has_origin(target: Path) -> bool:
    """Published means an origin remote, as template:publish leaves it (D.62)."""
    return git("remote", "get-url", "origin", cwd=target).returncode == 0


def observe(destination: Path, *, root: Path = ROOT) -> SetupRequest:
    """Generated, a repository, outside the source, published, and its hooks absent or not."""
    born = observe_birth(destination, root=root)
    target = Path(born.destination)
    origin, hooks = False, False
    # ONLY ITS OWN REPOSITORY: without .git, git would answer for an enclosing one.
    if born.already_repository:
        origin = _has_origin(target)
        hooks = _hooks_installed(target)
    return SetupRequest.model_validate(
        {
            "destination": born.destination,
            "answers_present": born.answers_present,
            "is_repository": born.already_repository,
            "inside_source": born.inside_source,
            "has_origin": origin,
            "hooks_installed": hooks,
        }
    )


def run_setup(target: Path) -> int:
    """The project's own setup, run as worktree:add runs a new worktree's (D.12)."""
    # ITS OWN VENV: the caller's VIRTUAL_ENV is removed, never inherited (D.12).
    environment = setup_environment(os.environ)
    done = subprocess.run(["mise", "run", "setup"], cwd=target, check=False, env=environment)
    return done.returncode


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    setup: Setup = run_setup,
) -> int:
    """template:setup <destination> -- its first setup ran, recorded here, or refused."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    made = observe(Path(args[0]), root=root)
    observed = made.model_dump(mode="json")
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "setup_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    exit_code = setup(Path(made.destination))
    if exit_code != 0:
        message = f"setup exited {exit_code} in {made.destination}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, message)
        return enforce(announce(COMMAND, stopped, "setup_failed", message, observed))
    # REPORTS WHAT RAN, NOT WHAT WAS MEANT: the exit code is the evidence.
    message = f"{made.destination}: its first setup ran, recorded here"
    return enforce(announce(COMMAND, decision, "project_set_up", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
