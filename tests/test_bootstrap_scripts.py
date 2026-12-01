# tests/test_bootstrap_scripts.py
"""One command sets the project up on macOS, Linux or Windows (D.528).

Collaborators may use any of the three. The flake pins one toolchain for all of them; the shell
entry builds it on macOS, Linux and WSL2, and the Windows entry brings Windows to WSL2 and runs
the shell entry there, so the toolchain never runs on Windows itself. Both scripts stay LF on
every checkout, or a Windows clone breaks the shell entry with a carriage return.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import yaml

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
PLATFORMS = ROOT / "contracts" / "platforms.toml"
SHELL = ROOT / "script" / "bootstrap.sh"
WINDOWS = ROOT / "script" / "bootstrap.ps1"
INSTALLER = "install.determinate.systems/nix"


class _Platform(Reading):
    name: str
    entry: str
    command: str


class _Platforms(Reading):
    platforms: tuple[_Platform, ...] = ()


def _declared() -> tuple[_Platform, ...]:
    text = PLATFORMS.read_text(encoding="utf-8")
    return from_document(_Platforms, tomllib.loads(text)).platforms


def test_every_platform_has_its_one_command_entry() -> None:
    """D.528: macOS, Linux and Windows each name an entry that exists and the command running it."""
    declared = {one.name: one for one in nonempty(_declared())}
    assert set(declared) == {"macos", "linux", "windows"}, sorted(declared)
    for platform in nonempty(declared.values()):
        assert (ROOT / platform.entry).is_file(), platform
        assert Path(platform.entry).name in platform.command, platform


def test_the_shell_bootstrap_runs_only_the_governed_steps() -> None:
    """D.528: the flake toolchain then setup; the Nix installer is the one piped download."""
    text = SHELL.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n"), text[:40]
    assert "nix develop --command mise run setup" in text, SHELL
    piped = [line for line in text.splitlines() if "| sh" in line or "| bash" in line]
    assert len(piped) == 1, piped
    assert INSTALLER in piped[0], piped
    assert "--no-verify" not in text, SHELL
    parsed = subprocess.run(["sh", "-n", str(SHELL)], capture_output=True, text=True, check=False)
    assert parsed.returncode == 0, parsed.stderr


def test_scripts_keep_lf_line_endings_on_every_checkout() -> None:
    """D.528: .gitattributes holds both entries to LF, and neither carries a carriage return."""
    rules = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "*.sh text eol=lf" in rules, rules
    assert "*.ps1 text eol=lf" in rules, rules
    for script in nonempty((SHELL, WINDOWS)):
        assert b"\r" not in script.read_bytes(), script


def test_ci_runs_the_shell_bootstrap_on_linux_and_macos() -> None:
    """D.528: the setup runs on both OSes, and the workflow is never a required check."""
    workflow = ROOT / ".github" / "workflows" / "bootstrap.yml"
    jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]
    matrix = jobs["bootstrap"]["strategy"]["matrix"]["os"]
    assert set(matrix) == {"ubuntu-latest", "ubuntu-24.04-arm", "macos-latest"}, matrix
    runs = [step.get("run", "") for step in nonempty(jobs["bootstrap"]["steps"])]
    assert "sh script/bootstrap.sh </dev/null" in runs, runs
    ruleset = (ROOT / "contracts" / "ruleset-develop-and-main.json").read_text(encoding="utf-8")
    assert "bootstrap" not in ruleset, "a path-filtered workflow must never be a required check"


def test_the_windows_entry_runs_the_toolchain_inside_wsl() -> None:
    """D.528: Windows reaches WSL2 with the pinned distro and hands over to the shell entry."""
    text = WINDOWS.read_text(encoding="utf-8")
    assert "wsl --status" in text, WINDOWS
    assert "wsl --install -d $Distro" in text, WINDOWS
    assert "$Distro = 'Ubuntu-24.04'" in text, WINDOWS
    assert "sh script/bootstrap.sh" in text, WINDOWS
    assert "nix develop" not in text, "the toolchain never runs on Windows itself"
    assert "/mnt/" not in text, "the project lives in the Linux home, never on a Windows drive"
