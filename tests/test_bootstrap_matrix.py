# tests/test_bootstrap_matrix.py
"""Every system the flake builds for has a bootstrap runner (A.31).

flake.nix declares the systems a collaborator may run; bootstrap.yml runs script/bootstrap.sh
on a GitHub-hosted runner for each, so no system is supported only on paper. arm64 Linux
standard runners serve private repositories since 2026-01-29.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLAKE = ROOT / "flake.nix"
WORKFLOW = ROOT / ".github" / "workflows" / "bootstrap.yml"

# THE GITHUB-HOSTED RUNNER EACH NIX SYSTEM BOOTS ON: macos-latest is Apple silicon.
RUNNER = {
    "aarch64-darwin": "macos-latest",
    "aarch64-linux": "ubuntu-24.04-arm",
    "x86_64-linux": "ubuntu-latest",
}


def _systems() -> set[str]:
    """The systems flake.nix declares."""
    found = re.search(r"systems = \[([^\]]*)\];", FLAKE.read_text(encoding="utf-8"))
    assert found is not None, "flake.nix declares no systems list"
    return set(re.findall(r'"([^"]+)"', found.group(1)))


def _runners() -> set[str]:
    """The runners the bootstrap matrix names."""
    text = WORKFLOW.read_text(encoding="utf-8")
    found = re.search(r"^ +os: \[([^\]]*)\]$", text, re.MULTILINE)
    assert found is not None, "bootstrap.yml declares no os matrix"
    return {name.strip() for name in found.group(1).split(",")}


def test_every_flake_system_has_a_bootstrap_runner() -> None:
    """A system the flake declares without a bootstrap runner is refused."""
    systems = _systems()
    assert systems, "flake.nix declares no systems"
    unmapped = systems - RUNNER.keys()
    assert not unmapped, f"no runner is known for {sorted(unmapped)}"
    missing = {RUNNER[system] for system in systems} - _runners()
    assert not missing, f"bootstrap.yml runs no bootstrap on {sorted(missing)}"
