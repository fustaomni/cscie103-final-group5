# tests/test_project_enforcement_points.py
"""Every committed runs package declares an enforcement point this repository holds (F.102).

The audit runs over this repository itself, inside the test gate CI runs, so a package added
without a declared point, or a point naming a task, gate or step that is not here, fails CI.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import enforcement_points

ROOT = Path(__file__).resolve().parents[1]


def test_every_committed_package_declares_a_point_it_holds() -> None:
    code = enforcement_points.main([], root=ROOT)
    assert code == 0, code


def test_the_publish_point_is_held_by_the_pr_task() -> None:
    """F.119: runs.publish is held by the pr task, which publishes through its judged push."""
    text = (ROOT / "contracts" / "enforcement-points.toml").read_text(encoding="utf-8")
    held = [one for one in tomllib.loads(text)["points"] if one["package"] == "runs.publish"]
    assert held == [{"package": "runs.publish", "kind": "task", "name": "pr"}], held
    # D.174: conftest replaces pr._publish in every test, so the seam is read from the source.
    tree = ast.parse((ROOT / "scripts" / "pr.py").read_text(encoding="utf-8"))
    imported = {
        alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "publish_push"
        for alias in node.names
    }
    seams: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            if names == ["_publish"]:
                seams.append(node.value.id)
    assert "publish" in imported, imported
    assert seams == ["publish"], seams
