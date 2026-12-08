# tests/test_worktree_env.py
"""A worktree's setup never inherits another checkout's virtual environment (D.12).

WHAT HAPPENED. worktree:add ran `mise run setup` in the new worktree with the
caller's whole environment, so uv saw VIRTUAL_ENV pointing at the main checkout's
.venv and warned on every worktree. 2026 practice: uv is not run FROM an
environment, it manages one -- never pass the caller's VIRTUAL_ENV, and clear
UV_PROJECT_ENVIRONMENT too; a clean environment, not a suppressed warning.

THE PAIR. setup-environment/v1 records which of uv's environment-selecting
variables setup would inherit; machine.setup decides none may.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

import pytest
from pydantic import JsonValue

import machine_trust
import worktree
import worktree_request
from nonvacuous import nonempty
from spine import Decision

_REAL_RUN = subprocess.run
SELECTING = ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV")


def test_setup_runs_without_the_callers_virtual_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere/.venv")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/elsewhere/env")
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    # THE FILL IS D.500's OWN PROOF: replaced here so this one never adds a real worktree.
    monkeypatch.setattr(worktree, "add_filled", lambda *args: None)
    # THE CLAIM IS D.425's OWN PROOF: replaced here so this one never publishes to origin.
    monkeypatch.setattr(worktree, "claim", lambda path, branch: True)
    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / slug)
    # THE REQUEST IS JUDGED FIRST (D.135); test_worktree_request.py proves its own refusals.

    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    # THE TRUSTS ARE D.427's OWN PROOFS, faked at the names cmd_add looks up; this proof is the
    # setup run's environment (D.12), which no longer follows a bare mise trust.
    trusted = machine_trust.TrustDecision(
        config="mise.toml",
        sha256="0",
        committed=True,
        trusted=True,
    )
    monkeypatch.setattr(worktree, "_trust", lambda path: trusted)
    monkeypatch.setattr(machine_trust, "trust_environments", lambda checkout, **_: ())
    given: dict[str, object] = {}

    def run(command: list[str], **kwargs: object) -> object:
        if command[:1] == ["mise"]:
            given[" ".join(command)] = kwargs.get("env")
            return subprocess.CompletedProcess(command, 0, "", "")
        stdin = kwargs.get("input")
        return _REAL_RUN(
            command,
            input=stdin if isinstance(stdin, str) else None,
            capture_output=True,
            text=True,
            check=False,
        )

    monkeypatch.setattr(subprocess, "run", run)
    assert worktree.cmd_add("probe") == 0
    assert set(given) == {"mise run setup"}
    for command, env in nonempty(given.items()):
        assert isinstance(env, dict), f"{command} inherited the caller's whole environment"
        assert not set(SELECTING) & set(env), f"{command} received {set(SELECTING) & set(env)}"
        assert env.get("PATH") == os.environ["PATH"]


def test_a_new_worktree_warms_the_type_checker_cache() -> None:
    """D.437: setup runs each types gate's mypy with its own cache, so the first gate is warm."""
    from check_all import GATES

    root = Path(__file__).resolve().parent.parent
    tasks = tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    setup = str(tasks["setup"]["run"])
    warming = str(tasks["types:warm"]["run"])
    assert "mise run types:warm" in setup, setup
    for gate in nonempty([gate for gate in GATES if gate.name.startswith("types (")]):
        warm = " ".join(gate.command).replace("uv run ", "uv run --no-sync ")
        assert warm in warming, warm


def _denied(observation: dict[str, JsonValue] | None) -> list[str]:
    from opa import denials

    payload: dict[str, JsonValue] = (
        {} if observation is None else {"setup_environment": observation}
    )
    return [d for d in denials("data.machine.setup.deny", payload) if d.startswith("[ERR_SETUP_")]


def test_the_policy_refuses_an_inherited_environment() -> None:
    from setup_env import SetupEnvironment

    leak = SetupEnvironment(selecting_variables=SELECTING, present=("VIRTUAL_ENV",))
    assert any(
        d.startswith("[ERR_SETUP_ENV_INHERITED]") for d in _denied(leak.model_dump(mode="json"))
    )


def test_the_policy_allows_a_clean_environment() -> None:
    """THE CONTROL: a policy refusing everything would pass the rest."""
    from setup_env import SetupEnvironment

    clean = SetupEnvironment(selecting_variables=SELECTING, present=())
    assert _denied(clean.model_dump(mode="json")) == []


def test_an_absent_observation_is_refused() -> None:
    assert any(d.startswith("[ERR_SETUP_ENV_UNOBSERVED]") for d in _denied(None))


def test_only_uvs_selecting_variables_are_removed() -> None:
    from setup_env import setup_environment

    caller = {
        "VIRTUAL_ENV": "/x",
        "UV_PROJECT_ENVIRONMENT": "/y",
        "PATH": "/bin",
        "UV_CACHE_DIR": "/c",
    }
    assert setup_environment(caller) == {"PATH": "/bin", "UV_CACHE_DIR": "/c"}
    assert "VIRTUAL_ENV" in caller, "the caller's own mapping must be left untouched"
