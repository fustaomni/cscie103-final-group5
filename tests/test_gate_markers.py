# tests/test_gate_markers.py
"""Every pytest marker the default run deselects has a gate that runs it (F.138).

pyproject.toml's addopts deselects markers from the hermetic run (`-m "not integration and not
spark"`). A deselected marker no gate selects is a set of proofs that exist and never execute:
worse than none, because they look like coverage. check:ci's gates must select each one.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path

from check_all import GATES
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent


def _deselected() -> set[str]:
    """The markers the default run's `-m` expression excludes."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    addopts = tomllib.loads(text)["tool"]["pytest"]["ini_options"]["addopts"]
    expression = addopts[addopts.index("-m") + 1]
    return set(re.findall(r"not (\w+)", expression))


def _unrun(markers: Iterable[str], commands: Iterable[Sequence[str]]) -> set[str]:
    """The markers no gate command selects with `-m <marker>`."""
    selected = {
        command[at + 1]
        for command in commands
        for at, part in enumerate(command[:-1])
        if part == "-m"
    }
    return set(markers) - selected


def test_every_deselected_marker_runs_in_a_gate() -> None:
    """F.138: integration and spark are each selected by a check:ci gate."""
    markers = nonempty(sorted(_deselected()))
    assert {"integration", "spark"} <= set(markers), markers
    missing = _unrun(markers, (gate.command for gate in GATES))
    assert missing == set(), missing


def test_a_marker_no_gate_runs_is_refused() -> None:
    """F.138: a deselected marker without a gate is named, not passed over."""
    commands = [("uv", "run", "pytest", "-m", "integration"), ("uv", "run", "pytest")]
    assert _unrun(["integration", "spark"], commands) == {"spark"}
