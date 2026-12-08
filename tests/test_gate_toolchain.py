# tests/test_gate_toolchain.py
"""The gate judges the toolchain it runs in (D.287).

The two Nix gates judge the Nix toolchain: the machine's installation and the flake. Inside nix
develop, which every task enters on the laptop and in CI, they run. Under a FAS mode that runs
the same tasks in bash with the flake's tools pinned by mise, there is no Nix to judge, so they
are skipped and said to be. Publication expects exactly what the snapshot runs, so it follows
the same toolchain, and the snapshot keeps the marker that names it.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

import check_all
import publish_policy
import snapshot_gate

NIX_GATES = {"nix contract", "nix flake"}


def _names(toolchain: check_all.Toolchain) -> set[str]:
    parameters = inspect.signature(check_all.selected).parameters
    assert "toolchain" in parameters, "the gate selection knows no toolchain"
    chosen = check_all.selected(check_all.GATES, hooks=False, toolchain=toolchain)
    return {spec.name for spec in chosen}


def test_the_nix_gates_run_only_in_the_nix_toolchain() -> None:
    inside, outside = _names("nix"), _names("mise")
    assert inside >= NIX_GATES, inside
    assert not NIX_GATES & outside, outside
    assert inside - outside == NIX_GATES, inside - outside


def test_the_toolchain_is_read_from_the_nix_shell_marker() -> None:
    assert hasattr(check_all, "current_toolchain"), "the gate cannot tell which toolchain it is in"
    assert check_all.current_toolchain({"IN_NIX_SHELL": "impure"}) == "nix"
    assert check_all.current_toolchain({"IN_NIX_SHELL": "pure"}) == "nix"
    assert check_all.current_toolchain({"PATH": "/usr/bin"}) == "mise"


def test_publication_expects_only_the_gates_its_toolchain_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("IN_NIX_SHELL", raising=False)
    outside = publish_policy.expected()
    hooked = tuple(spec.name for spec in check_all.selected(check_all.GATES, hooks=True))
    assert "nix contract" not in outside, outside
    assert outside == hooked, (outside, hooked)
    monkeypatch.setenv("IN_NIX_SHELL", "impure")
    assert "nix contract" in publish_policy.expected()


def test_the_snapshot_keeps_the_nix_shell_marker() -> None:
    source = {"IN_NIX_SHELL": "impure", "UNLISTED_SECRET": "x"}
    kept = snapshot_gate.allowed_environment(source, Path("/snapshot"), Path("/venv"))
    assert kept.get("IN_NIX_SHELL") == "impure", kept
    assert "UNLISTED_SECRET" not in kept, kept


def test_the_snapshot_keeps_the_devshell_inputs() -> None:
    """D.542: toolchain/v1 reads the devShell from these, so the snapshot keeps them by name."""
    inputs = "/nix/store/0000-git-2.52.0"
    source = {"nativeBuildInputs": inputs, "buildInputs": inputs, "UNLISTED_SECRET": "x"}
    kept = snapshot_gate.allowed_environment(source, Path("/snapshot"), Path("/venv"))
    assert kept.get("nativeBuildInputs") == inputs, kept
    assert kept.get("buildInputs") == inputs, kept
    assert "UNLISTED_SECRET" not in kept, kept
