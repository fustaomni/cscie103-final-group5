# tests/test_mutation_check_markers.py
"""mutation:check runs each killer it names, whatever the killer's markers (F.135).

The project's addopts deselects spark and integration tests from the default run. A killer in
such a module was deselected before it ran, pytest exited 5, and the check could judge nothing.
Each proof runs a killer through the check's own runner in a project whose addopts excludes it.

A REAL PYTEST IN A REAL PROJECT; NOTHING IS FAKED.
"""

from __future__ import annotations

from pathlib import Path

import mutation_check

CONFIG = (
    "[tool.pytest.ini_options]\n"
    'markers = ["slow: excluded from the default run"]\n'
    'addopts = ["-m", "not slow"]\n'
)
MODULE = (
    "import pytest\n"
    "\n"
    "pytestmark = pytest.mark.slow\n"
    "\n"
    "\n"
    "def test_held() -> None:\n"
    "    assert True\n"
    "\n"
    "\n"
    "def test_broken() -> None:\n"
    "    assert False\n"
)


def _project(root: Path) -> Path:
    (root / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_marked.py").write_text(MODULE, encoding="utf-8")
    return root


def test_a_killer_the_default_run_deselects_still_runs(tmp_path: Path) -> None:
    ran = mutation_check._run(_project(tmp_path), "tests/test_marked.py::test_held")
    # 5 IS NO TEST COLLECTED: the killer was deselected, which is the failure this guards.
    assert ran.exit_code == 0, ran


def test_a_marked_killer_that_fails_is_reported_as_failing(tmp_path: Path) -> None:
    ran = mutation_check._run(_project(tmp_path), "tests/test_marked.py::test_broken")
    assert ran.exit_code == 1, ran
