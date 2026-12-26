# tests/test_mise_runner.py
"""The devShell carries mise from a pinned nixpkgs commit, and nothing global changes (D.472).

Every task body runs inside the devShell, so the mise it calls is the flake's, from the
nixpkgs-mise input pinned to one commit. mise:bootstrap pins the version it verifies and keeps
mise out of the Nix profile, so siblings on this machine keep their own. A proof reads that
commit's package file, as test_fas_mode reads each FAS tool's.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RAW = "https://raw.githubusercontent.com/NixOS/nixpkgs"
PACKAGE = "pkgs/by-name/mi/mise/package.nix"
VERSION = re.compile(r'^\s*version\s*=\s*"([^"]+)";', re.MULTILINE)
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


def _fetch(url: str) -> subprocess.CompletedProcess[str]:
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "60"]
    # F.269: as F.266 gave test_fas_mode, a timeout, 408, 429 or 5xx from the raw host is retried
    # with curl's own exponential backoff; a 404 or any other permanent answer fails at once.
    command += ["--retry", "4", "--retry-max-time", "120"]
    return subprocess.run([*command, url], capture_output=True, text=True, check=False)


def test_a_transient_answer_for_the_mise_pin_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.269: curl retries a timeout, 408, 429 or 5xx with backoff, so one outage never fails."""
    seen: list[list[str]] = []

    def answered(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="pinned", stderr="")

    monkeypatch.setattr(subprocess, "run", answered)
    _fetch(f"{RAW}/rev/{PACKAGE}")
    (command,) = seen
    assert command[command.index("--retry") + 1] == "4", command
    assert "--retry-all-errors" not in command, command


@pytest.mark.integration
def test_the_pinned_commit_ships_the_pinned_mise() -> None:
    url = f"{RAW}/{_commit()}/{PACKAGE}"
    done = _fetch(url)
    assert done.returncode == 0, (url, done.stderr)
    found = VERSION.search(done.stdout)
    assert found is not None and found.group(1) == _pin("version"), (url, found)
