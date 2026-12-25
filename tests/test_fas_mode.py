# tests/test_fas_mode.py
"""The FAS mode is tracked, and it is the flake's toolchain (D.289).

FAS OnDemand has no Nix, so tasks cannot enter nix develop. mise.ood.toml, selected with
MISE_ENV=ood, runs them in bash and pins through mise the tools flake.lock's nixpkgs resolves.
It is tracked so every checkout of a commit carries it, pr's snapshot included. Each tool maps
to the nixpkgs attribute the flake installs and the file nixpkgs reads its version from.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODE = ROOT / "mise.ood.toml"
RAW = "https://raw.githubusercontent.com/NixOS/nixpkgs"
VERSION = re.compile(r'^\s*version\s*=\s*"([^"]+)";', re.MULTILINE)
TEMURIN = "pkgs/development/compilers/temurin-bin/sources.json"
# THE CLI IS THE FLAKE'S RELEASE PIN, NOT NIXPKGS' (D.86): flake.nix builds databricks-cli from the
# release archive it pins by SHA-256, so its version is read there; nixpkgs moving it is not drift.
FLAKE_RELEASE = "flake.nix#release"
RELEASE = re.compile(r"releases/download/v([0-9][0-9.]*)/databricks_cli_")
SOURCES = {
    "betterleaks": ("betterleaks", "pkgs/by-name/be/betterleaks/package.nix"),
    "databricks-cli": ("databricks-cli", FLAKE_RELEASE),
    "gh": ("gh", "pkgs/by-name/gh/gh/package.nix"),
    "java": ("temurin-bin-17", f"{TEMURIN}#hotspot.linux.jdk.openjdk17.x86_64.version"),
    "lefthook": ("lefthook", "pkgs/by-name/le/lefthook/package.nix"),
    "opa": ("open-policy-agent", "pkgs/by-name/op/open-policy-agent/package.nix"),
    "osv-scanner": ("osv-scanner", "pkgs/by-name/os/osv-scanner/package.nix"),
    "regal": ("regal", "pkgs/by-name/re/regal/package.nix"),
    "uv": ("uv", "pkgs/by-name/uv/uv/package.nix"),
    "zizmor": ("zizmor", "pkgs/by-name/zi/zizmor/package.nix"),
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


def test_a_transient_answer_from_the_raw_host_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.266: curl retries a timeout, 408, 429 or 5xx with backoff, so one outage never fails."""
    seen: list[list[str]] = []

    def answered(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="pinned", stderr="")

    monkeypatch.setattr(subprocess, "run", answered)
    _fetch(f"{RAW}/rev/pkgs/by-name/x/x/package.nix")
    (command,) = seen
    assert command[command.index("--retry") + 1] == "4", command
    assert "--retry-all-errors" not in command, command


def _fetch(url: str) -> str:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "60"]
    # F.266: a timeout, 408, 429 or 5xx from the raw host is transient, so curl retries it with
    # its own exponential backoff; a 404 or any other permanent answer still fails at once.
    command += ["--retry", "4", "--retry-max-time", "120"]
    done = subprocess.run([*command, url], capture_output=True, text=True, check=False)
    assert done.returncode == 0, (url, done.stderr)
    return done.stdout


def _shipped(revision: str, source: str) -> str:
    if source == FLAKE_RELEASE:
        pinned = RELEASE.search((ROOT / "flake.nix").read_text(encoding="utf-8"))
        return pinned.group(1) if pinned else "no release pin in flake.nix"
    path, _, key = source.partition("#")
    text = _fetch(f"{RAW}/{revision}/{path}")
    if not key:
        found = VERSION.search(text)
        return found.group(1) if found else f"no version in {path}"
    value: object = json.loads(text)
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return str(value)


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
    lock = json.loads((ROOT / "flake.lock").read_text(encoding="utf-8"))
    revision = lock["nodes"]["nixpkgs"]["locked"]["rev"]
    shipped = {tool: _shipped(revision, SOURCES[tool][1]) for tool in _tools()}
    drifted = {t: (_tools()[t], v) for t, v in shipped.items() if not _same(_tools()[t], v)}
    assert not drifted, drifted
