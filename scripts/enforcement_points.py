# scripts/enforcement_points.py
"""enforcement:points -- every runs.* policy package names the point that enforces it (F.102).

contracts/enforcement-points.toml declares, for each package under policies/runs, the mise task
that consults it before acting or the check_all gate that runs it; one package may name several.
The observation records every package the policies declare, every declared point, the tasks
mise.toml defines and the gates check_all.py names. runs.enforcement_points decides.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "enforcement:points"
SUBJECT = "enforcement_points"
POLICY = ROOT / "policies" / "runs" / "enforcement_points"
ENTRYPOINT = "data.runs.enforcement_points.deny"
USAGE = "usage: enforcement_points.main() takes no arguments"
REGISTRY = Path("contracts") / "enforcement-points.toml"
RUNS = Path("policies") / "runs"
CHECK_ALL = Path("scripts") / "check_all.py"
MISE = Path("mise.toml")
PLAN = Path("context") / "plan.toml"
PACKAGE_LINE = re.compile(r"^package\s+(runs(?:\.\w+)+)\s*$", re.MULTILINE)

Kind = Literal["task", "gate", "planned"]


class Point(Contract):
    """One declared enforcement point: the task or gate that consults a runs package."""

    package: str = Field(pattern=r"^runs(\.\w+)+$")
    kind: Kind
    name: str = Field(min_length=1)


class _Registry(Contract):
    """contracts/enforcement-points.toml: the declared enforcement points."""

    contract: str = Field(pattern=r"^enforcement-points/v1$")
    points: tuple[Point, ...] = ()


class _Mise(Reading):
    """mise.toml, read only for the names of the tasks it defines."""

    tasks: dict[str, object] = Field(default_factory=dict)


class EnforcementPoints(Contract):
    """enforcement-points-audit/v1: the packages, the declared points and what the repo holds."""

    CONTRACT_ID: ClassVar[str] = "enforcement-points-audit/v1"

    contract: Literal["enforcement-points-audit/v1"] = "enforcement-points-audit/v1"
    packages: tuple[str, ...]
    points: tuple[Point, ...]
    tasks: tuple[str, ...]
    gates: tuple[str, ...]
    steps: tuple[str, ...]


def _packages(root: Path) -> tuple[str, ...]:
    """Every package a rule file under policies/runs declares, each counted once."""
    found: set[str] = set()
    for rule in (root / RUNS).rglob("*.rego"):
        if not rule.name.endswith("_test.rego"):
            found.update(PACKAGE_LINE.findall(rule.read_text(encoding="utf-8")))
    return tuple(sorted(found))


def _points(root: Path) -> tuple[Point, ...]:
    """The declared points; a missing registry declares none, so every package is refused."""
    registry = root / REGISTRY
    if not registry.is_file():
        return ()
    text = registry.read_text(encoding="utf-8")
    return from_document(_Registry, tomllib.loads(text)).points


def _tasks(root: Path) -> tuple[str, ...]:
    """Every task mise.toml defines."""
    text = (root / MISE).read_text(encoding="utf-8")
    return tuple(sorted(from_document(_Mise, tomllib.loads(text)).tasks))


def _gates_value(node: ast.AST) -> ast.expr | None:
    """The value bound to GATES, annotated or not."""
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.value if node.target.id == "GATES" else None
    if isinstance(node, ast.Assign):
        named = any(isinstance(one, ast.Name) and one.id == "GATES" for one in node.targets)
        return node.value if named else None
    return None


def _spelled(keyword: ast.keyword) -> str | None:
    """The string a name= keyword spells, or None for any other keyword or a computed name."""
    value = keyword.value
    if keyword.arg != "name" or not isinstance(value, ast.Constant):
        return None
    return value.value if isinstance(value.value, str) else None


def _gates(root: Path) -> tuple[str, ...]:
    """Every gate name check_all.py's GATES spells as a literal name= keyword."""
    check_all = root / CHECK_ALL
    if not check_all.is_file():
        return ()
    names: list[str] = []
    for node in ast.walk(ast.parse(check_all.read_text(encoding="utf-8"))):
        value = _gates_value(node)
        if value is None:
            continue
        names.extend(
            name
            for call in ast.walk(value)
            if isinstance(call, ast.Call)
            for keyword in call.keywords
            if (name := _spelled(keyword)) is not None
        )
    return tuple(names)


class _Step(Reading):
    """One plan step, read only for its id."""

    id: str


class _Plan(Reading):
    """context/plan.toml, read only for the step ids a planned point may name."""

    steps: tuple[_Step, ...] = ()


def _steps(root: Path) -> tuple[str, ...]:
    """Every step id the plan holds; a missing plan holds none, so every planned point fails."""
    plan = root / PLAN
    if not plan.is_file():
        return ()
    text = plan.read_text(encoding="utf-8")
    return tuple(one.id for one in from_document(_Plan, tomllib.loads(text)).steps)


def observe(root: Path) -> EnforcementPoints:
    """The packages, the declared points and the tasks and gates the repository holds."""
    return EnforcementPoints(
        packages=_packages(root),
        points=_points(root),
        tasks=_tasks(root),
        gates=_gates(root),
        steps=_steps(root),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """enforcement:points: observed, judged by runs.enforcement_points, reported in one pass."""
    if list(argv or []):
        rejected = schema_verdict(SUBJECT, EnforcementPoints, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    observed = observe(root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "enforcement_points_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.packages)} runs package(s), each enforced at a point it names"
    return enforce(announce(COMMAND, decision, "enforcement_points_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
