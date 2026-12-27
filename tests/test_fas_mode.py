# tests/test_fas_mode.py
"""The FAS mode is tracked, and it is the flake's toolchain (D.289).

FAS OnDemand has no Nix, so tasks cannot enter nix develop. mise.ood.toml, selected with
MISE_ENV=ood, runs them in bash and pins through mise the tools flake.lock's nixpkgs resolves.
It is tracked so every checkout of a commit carries it, pr's snapshot included. Each tool maps
to the nixpkgs attribute the flake installs, whose version the locked nixpkgs input gives.
"""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODE = ROOT / "mise.ood.toml"
# A PIN IS JUDGED AGAINST THE LOCK, NEVER A HOST (F.273): nix eval reads each attribute's version
# from the nixpkgs flake.lock pins, offline, for the x86_64-linux system FAS OnDemand runs, so a 503
# from GitHub's raw host can no longer fail a pull request's gate.
SYSTEM = "x86_64-linux"
NIXPKGS = "nixpkgs"
# THE CLI IS THE FLAKE'S RELEASE PIN, NOT NIXPKGS' (D.86): flake.nix builds databricks-cli from the
# release archive it pins by SHA-256, so its version is read there; nixpkgs moving it is not drift.
FLAKE_RELEASE = "flake.nix#release"
RELEASE = re.compile(r"releases/download/v([0-9][0-9.]*)/databricks_cli_")
SOURCES = {
    "betterleaks": ("betterleaks", NIXPKGS),
    "databricks-cli": ("databricks-cli", FLAKE_RELEASE),
    "gh": ("gh", NIXPKGS),
    "java": ("temurin-bin-17", NIXPKGS),
    "lefthook": ("lefthook", NIXPKGS),
    "opa": ("open-policy-agent", NIXPKGS),
    "osv-scanner": ("osv-scanner", NIXPKGS),
    "regal": ("regal", NIXPKGS),
    "uv": ("uv", NIXPKGS),
    "zizmor": ("zizmor", NIXPKGS),
}


def _mode() -> dict[str, object]:
    assert MODE.is_file(), "no tracked FAS mode: a snapshot of the commit could not carry it"
    return tomllib.loads(MODE.read_text(encoding="utf-8"))


def _tools() -> dict[str, str]:
    tools = _mode().get("tools")
    assert isinstance(tools, dict), "the FAS mode pins no tools"
    return {str(name): str(pin) for name, pin in tools.items()}


def test_the_fas_mode_keeps_temporary_files_on_node_local_storage() -> None:
    """D.447: /tmp on a FAS OnDemand job is network Lustre, so temporary I/O goes to /dev/shm."""
    env = _mode().get("env")
    assert isinstance(env, dict), "the FAS mode sets no environment"
    # THE LITERAL IS THE REQUIREMENT (D.447): the value under test, never a path written to.
    assert env.get("TMPDIR") == "/dev/shm", env  # noqa: S108


def _locked(flake_input: str, attribute: str) -> str:
    """F.273: the version the locked input gives an attribute, evaluated offline from flake.lock."""
    installable = f"{flake_input}#legacyPackages.{SYSTEM}.{attribute}.version"
    command = ["nix", "eval", "--offline", "--inputs-from", str(ROOT), "--raw", installable]
    done = subprocess.run(command, capture_output=True, text=True, check=False, cwd=ROOT)
    assert done.returncode == 0, (installable, done.stderr)
    return done.stdout.strip()


def _shipped(attribute: str, source: str) -> str:
    if source == FLAKE_RELEASE:
        pinned = RELEASE.search((ROOT / "flake.nix").read_text(encoding="utf-8"))
        return pinned.group(1) if pinned else "no release pin in flake.nix"
    return _locked(source, attribute)


def test_a_pin_is_read_from_the_locked_nixpkgs_not_the_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.273: nix eval reads the version offline from the lock, so no host is ever asked."""
    seen: list[list[str]] = []

    def answered(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="1.2.3\n", stderr="")

    monkeypatch.setattr(subprocess, "run", answered)
    assert _shipped("gh", NIXPKGS) == "1.2.3"
    (command,) = seen
    assert command[:3] == ["nix", "eval", "--offline"], command
    assert command[command.index("--inputs-from") + 1] == str(ROOT), command
    assert command[-1] == "nixpkgs#legacyPackages.x86_64-linux.gh.version", command


def _same(pin: str, version: str) -> bool:
    bare = pin.removeprefix("temurin-")
    return bare == version or bare.startswith((f"{version}.", f"{version}+"))


def test_the_fas_mode_runs_tasks_in_bash() -> None:
    task_config = _mode().get("task_config")
    assert isinstance(task_config, dict), "the FAS mode sets no task shell"
    assert task_config.get("shell") == "bash -c", task_config


def test_the_fas_mode_pins_the_flakes_tools() -> None:
    tools = _tools()
    assert set(tools) == set(SOURCES), set(tools) ^ set(SOURCES)
    flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
    names = [nix for nix, _ in SOURCES.values()]
    absent = [nix for nix in names if not re.search(rf"\b{re.escape(nix)}\b", flake)]
    assert not absent, absent


@pytest.mark.integration
def test_every_pin_is_the_version_the_lock_resolves() -> None:
    shipped = {tool: _shipped(*SOURCES[tool]) for tool in _tools()}
    drifted = {t: (_tools()[t], v) for t, v in shipped.items() if not _same(_tools()[t], v)}
    assert not drifted, drifted
