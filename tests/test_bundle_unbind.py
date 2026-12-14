# tests/test_bundle_unbind.py
"""F.228: bundle:unbind forgets only a declared schema or volume the plan would recreate.

THE TASK ITSELF IS DRIVEN: each proof calls main() with the declarations, the plan and the unbind
faked, and reads its exit code, the reason it announced and every unbind it ran. Nothing reaches
Databricks.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence

import pytest

import bundle_unbind

DECLARED = {
    "schemas": ("prosumers",),
    "volumes": ("prosumers_raw", "prosumers_audit"),
    "jobs": ("prosumers_daily",),
}


def _plan(actions: Mapping[str, str]) -> Callable[[str], tuple[int, str]]:
    plan = {key: {"action": action, "changes": {}} for key, action in actions.items()}
    return lambda _target: (0, json.dumps({"plan": plan}))


def _ran(
    args: Sequence[str],
    actions: Mapping[str, str],
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, list[tuple[str, ...]]]:
    calls: list[tuple[str, ...]] = []

    def unbind(argv: tuple[str, ...]) -> int:
        calls.append(argv)
        return 0

    code = bundle_unbind.main(
        list(args), declared=lambda _target: DECLARED, plan=_plan(actions), unbind=unbind
    )
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said), calls


def test_a_declared_schema_the_plan_would_recreate_is_unbound(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.228: the schema and volume the plan recreates are unbound by name, on the target."""
    actions = {
        "resources.schemas.prosumers": "recreate",
        "resources.volumes.prosumers_raw": "recreate",
    }
    keys = ["prod", "schemas.prosumers", "volumes.prosumers_raw"]
    code, said, calls = _ran(keys, actions, capsys)
    assert code == 0, said
    assert calls == [
        ("databricks", "bundle", "deployment", "unbind", "prosumers", "-t", "prod"),
        ("databricks", "bundle", "deployment", "unbind", "prosumers_raw", "-t", "prod"),
    ], calls


def test_a_key_already_unbound_is_skipped(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: a rerun after a partial unbind finishes the rest and never unbinds twice."""
    actions = {
        "resources.schemas.prosumers": "create",
        "resources.volumes.prosumers_raw": "recreate",
    }
    keys = ["prod", "schemas.prosumers", "volumes.prosumers_raw"]
    code, said, calls = _ran(keys, actions, capsys)
    assert code == 0, said
    assert calls == [
        ("databricks", "bundle", "deployment", "unbind", "prosumers_raw", "-t", "prod"),
    ], calls


def test_a_key_the_plan_only_updates_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: a schema the plan would only update keeps its binding, and nothing is unbound."""
    actions = {"resources.schemas.prosumers": "update"}
    code, said, calls = _ran(["prod", "schemas.prosumers"], actions, capsys)
    assert code != 0, said
    assert "would update schemas.prosumers" in said, said
    assert calls == [], calls


def test_a_job_key_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: a job is never unbound, even one the plan would recreate."""
    actions = {"resources.jobs.prosumers_daily": "recreate"}
    code, said, calls = _ran(["prod", "jobs.prosumers_daily"], actions, capsys)
    assert code != 0, said
    assert "jobs.prosumers_daily is not schemas.<name> or volumes.<name>" in said, said
    assert calls == [], calls


def test_an_undeclared_key_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: a schema the bundle does not declare for the target is never unbound."""
    actions = {"resources.schemas.stranger": "recreate"}
    code, said, calls = _ran(["prod", "schemas.stranger"], actions, capsys)
    assert code != 0, said
    assert "schemas.stranger is not declared for prod" in said, said
    assert calls == [], calls


def test_an_unreadable_plan_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """F.228: a plan that could not be read unbinds nothing."""
    calls: list[tuple[str, ...]] = []

    def unbind(argv: tuple[str, ...]) -> int:
        calls.append(argv)
        return 0

    code = bundle_unbind.main(
        ["prod", "schemas.prosumers"],
        declared=lambda _target: DECLARED,
        plan=lambda _target: (1, ""),
        unbind=unbind,
    )
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    assert code != 0, said
    assert "the prod plan is not readable as data" in str(said), said
    assert calls == [], calls
