# tests/test_load_bearing_tally_gate.py
"""F.121: the load-bearing tally is WIRED into CI, not just implemented.

A gate that is never selected can never fire, and silence is not evidence. This proof reads the
gate registry itself and requires exactly one load-bearing tally gate that CI selects under every
toolchain, so deleting or renaming the wiring turns the build red.
"""

from __future__ import annotations

from typing import Literal

import pytest

from check_all import GATES, selected

GATE = ("scripts/load_bearing_tally.py",)


@pytest.mark.parametrize("toolchain", ["nix", "mise"])
def test_the_load_bearing_tally_gate_runs_in_ci(toolchain: Literal["nix", "mise"]) -> None:
    """F.121: CI selects the one gate that runs the load-bearing tally."""
    wired = [gate for gate in GATES if tuple(gate.command[-1:]) == GATE]
    assert len(wired) == 1, wired
    gate = wired[0]
    assert gate.runs_in_ci, gate
    assert gate in selected(GATES, hooks=False, ci=True, toolchain=toolchain), gate
