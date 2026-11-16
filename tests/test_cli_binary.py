# tests/test_cli_binary.py
"""The devShell takes databricks-cli's release binary, never a source build (D.130).

nixpkgs marks the CLI unfree, and unfree software is never built or cached by Hydra, so every
machine compiled it. FAS already pins the release (mise.ood.toml); the flake follows that pin.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_databricks_cli_is_a_pinned_release_binary() -> None:
    pinned = tomllib.loads((ROOT / "mise.ood.toml").read_text(encoding="utf-8"))["tools"]
    version = str(pinned["databricks-cli"])
    flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
    assert f"releases/download/v{version}/databricks_cli_{version}_" in flake, version
