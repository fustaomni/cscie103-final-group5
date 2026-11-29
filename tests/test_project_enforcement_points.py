# tests/test_project_enforcement_points.py
"""Every committed runs package declares an enforcement point this repository holds (F.102).

The audit runs over this repository itself, inside the test gate CI runs, so a package added
without a declared point, or a point naming a task, gate or step that is not here, fails CI.
"""

from __future__ import annotations

from pathlib import Path

import enforcement_points

ROOT = Path(__file__).resolve().parents[1]


def test_every_committed_package_declares_a_point_it_holds() -> None:
    code = enforcement_points.main([], root=ROOT)
    assert code == 0, code
