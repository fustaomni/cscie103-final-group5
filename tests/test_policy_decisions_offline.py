# tests/test_policy_decisions_offline.py
"""policy decisions judges the committed bundle fixture, offline (D.288).

It is a hook gate, and hooks run offline. The resolved bundle it judges is committed by
update_fixtures.py, identity redacted, and the CI-only fixtures gate fails whenever that file
differs from the live bundle. So the hooks judge exactly what CI keeps true, with no Databricks
credentials. That is sound only while no bundle policy reads a field the fixture scrubs, which
the last proof keeps true.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

import evaluate_policies
import update_fixtures

POLICIES = Path(__file__).resolve().parent.parent / "policies" / "bundle"


def test_the_bundle_is_judged_from_the_committed_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    def live(*_: object, **__: object) -> object:
        raise AssertionError("the hook gate called the Databricks CLI")

    monkeypatch.setattr(evaluate_policies, "cli", live, raising=False)
    judged = evaluate_policies.bundle_input().model_dump(mode="json", exclude_unset=True)
    committed = json.loads(update_fixtures.FIXTURE.read_text(encoding="utf-8"))
    assert committed["resources"], "the fixture holds no resources to judge"
    assert judged["resources"] == committed["resources"], judged.keys()


def test_the_fixture_judged_is_the_one_ci_keeps_current() -> None:
    parameter = inspect.signature(evaluate_policies.bundle_input).parameters.get("fixture")
    assert parameter is not None, "bundle_input names no fixture to read"
    assert parameter.default == update_fixtures.FIXTURE, parameter.default


def test_no_bundle_policy_reads_a_field_the_fixture_scrubs() -> None:
    sources = {path.name: path.read_text(encoding="utf-8") for path in POLICIES.glob("*.rego")}
    assert sources, f"no bundle policy under {POLICIES}"
    assert update_fixtures.SCRUBBED_PATHS, "the fixture scrubs nothing"
    read = {
        f"input.{'.'.join(path)}": name
        for path in update_fixtures.SCRUBBED_PATHS
        for name, text in sources.items()
        if f"input.{'.'.join(path)}" in text
    }
    assert not read, read
