# tests/test_enforcement_points.py
"""F.102: every runs.* policy package names the point that enforces it, and that point exists.

contracts/enforcement-points.toml declares, for each package under policies/runs, the mise task
that consults it before acting or the check_all gate that runs it. scripts/enforcement_points.py
observes the packages, the declared points, the tasks mise.toml holds and the gates check_all.py
names; runs.enforcement_points refuses a package with no declared point and a declared point the
repository does not hold, so a proven pair can never sit unenforced.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
POLICY = "package runs.alpha\n"
MISE = '[tasks."alpha:run"]\nrun = "true"\n'
CHECK_ALL = 'GATES = (\n    GateSpec(\n        name="alpha gate",\n    ),\n)\n'
HEAD = 'contract = "enforcement-points/v1"\n'
PLAN = '[[steps]]\nid = "D.1"\n'


def _points() -> ModuleType:
    """The observation module, asserted present so a missing one fails on behaviour."""
    found = importlib.util.find_spec("enforcement_points")
    assert found is not None, "scripts/enforcement_points.py observes the enforcement points"
    return importlib.import_module("enforcement_points")


def _repo(tmp_path: Path, point: str) -> Path:
    """A repository with one runs package, one task, one gate and the given declared point."""
    root = tmp_path / "repo"
    package = root / "policies" / "runs" / "alpha"
    package.mkdir(parents=True)
    (package / "alpha.rego").write_text(POLICY, encoding="utf-8")
    (root / "scripts").mkdir()
    (root / "scripts" / "check_all.py").write_text(CHECK_ALL, encoding="utf-8")
    (root / "contracts").mkdir()
    registry = HEAD if not point else HEAD + "\n[[points]]\n" + point
    (root / "contracts" / "enforcement-points.toml").write_text(registry, encoding="utf-8")
    (root / "mise.toml").write_text(MISE, encoding="utf-8")
    (root / "context").mkdir()
    (root / "context" / "plan.toml").write_text(PLAN, encoding="utf-8")
    return root


def _judged(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = _points().main([], root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def _point(kind: str, name: str) -> str:
    return f'package = "runs.alpha"\nkind = "{kind}"\nname = "{name}"\n'


def test_a_runs_package_without_a_declared_point_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A policy nothing consults decides nothing: it is advisory, not a control."""
    code, said = _judged(_repo(tmp_path, ""), capsys)
    assert code == 2, said
    assert "runs.alpha declares no enforcement point" in said


def test_a_declared_point_the_repository_does_not_hold_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Naming a task no mise.toml defines is a promise of enforcement nothing keeps."""
    code, said = _judged(_repo(tmp_path, _point("task", "alpha:missing")), capsys)
    assert code == 2, said
    assert "runs.alpha names task alpha:missing, which the repository does not hold" in said


@pytest.mark.parametrize(("kind", "name"), [("task", "alpha:run"), ("gate", "alpha gate")])
def test_a_package_with_a_held_point_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, name: str
) -> None:
    """A task mise.toml defines, or a gate check_all.py names, is a real enforcement point."""
    code, said = _judged(_repo(tmp_path, _point(kind, name)), capsys)
    assert code == 0, said


def test_a_planned_point_naming_no_plan_step_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A gap held for a step nobody planned is a baseline that never shrinks."""
    code, said = _judged(_repo(tmp_path, _point("planned", "D.999")), capsys)
    assert code == 2, said
    assert "runs.alpha is planned under D.999, which the plan does not hold" in said


def test_a_planned_point_naming_a_registered_step_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A gap held for a registered step is tracked work, not an unenforced pair."""
    code, said = _judged(_repo(tmp_path, _point("planned", "D.1")), capsys)
    assert code == 0, said
