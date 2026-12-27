# tests/test_mise_runner.py
"""The devShell carries mise from a pinned nixpkgs commit, and nothing global changes (D.472).

Every task body runs inside the devShell, so the mise it calls is the flake's, from the
nixpkgs-mise input pinned to one commit. mise:bootstrap pins the version it verifies and keeps
mise out of the Nix profile, so siblings on this machine keep their own. A proof evaluates the
mise version that commit ships from the lock, offline, as test_fas_mode does each FAS tool's.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# F.273: THE MISE PIN IS JUDGED AGAINST THE LOCK, NEVER GITHUB'S RAW HOST.
SYSTEM = "x86_64-linux"
MISE_INPUT = re.compile(r'nixpkgs-mise[.]url = "github:NixOS/nixpkgs/([0-9a-f]{40})";')
SHELL_MISE = "nixpkgs-mise.legacyPackages.${pkgs.stdenv.hostPlatform.system}.mise"


def _tasks() -> str:
    return (ROOT / "mise.toml").read_text(encoding="utf-8")


def _flake() -> str:
    return (ROOT / "flake.nix").read_text(encoding="utf-8")


def _commit() -> str:
    found = MISE_INPUT.search(_flake())
    assert found is not None, "flake.nix pins no nixpkgs-mise commit"
    return found.group(1)


def _pin(name: str) -> str:
    found = re.search(rf'^{name}="([^"]+)"$', _tasks(), re.MULTILINE)
    assert found is not None, f"mise:bootstrap pins no {name}"
    return found.group(1)


def test_the_runner_task_pins_a_nixpkgs_commit_and_mise_version() -> None:
    assert '[tasks."mise:bootstrap"]' in _tasks()
    assert re.fullmatch(r"[0-9a-f]{40}", _commit()), _commit()
    assert re.fullmatch(r"[0-9]{4}[.][0-9]+[.][0-9]+", _pin("version")), _pin("version")
    assert SHELL_MISE in _flake()
    assert "nix profile add" not in _tasks()


def _locked_mise() -> subprocess.CompletedProcess[str]:
    """F.273: the mise the locked nixpkgs-mise input ships, evaluated offline from flake.lock."""
    installable = f"nixpkgs-mise#legacyPackages.{SYSTEM}.mise.version"
    command = ["nix", "eval", "--offline", "--inputs-from", str(ROOT), "--raw", installable]
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=ROOT)


def test_the_mise_pin_is_read_from_the_locked_input_not_the_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.273: nix eval reads the mise version offline from the lock, so no host is ever asked."""
    seen: list[list[str]] = []

    def answered(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="2026.10.17", stderr="")

    monkeypatch.setattr(subprocess, "run", answered)
    _locked_mise()
    (command,) = seen
    assert command[:3] == ["nix", "eval", "--offline"], command
    assert command[command.index("--inputs-from") + 1] == str(ROOT), command
    assert command[-1] == "nixpkgs-mise#legacyPackages.x86_64-linux.mise.version", command


@pytest.mark.integration
def test_the_pinned_commit_ships_the_pinned_mise() -> None:
    lock = json.loads((ROOT / "flake.lock").read_text(encoding="utf-8"))
    locked = lock["nodes"]["nixpkgs-mise"]["locked"]["rev"]
    assert locked == _commit(), (locked, _commit())
    done = _locked_mise()
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == _pin("version"), (done.stdout, _pin("version"))
